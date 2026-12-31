import os, sys, re, uuid, threading, webbrowser
from pathlib import Path
from urllib.parse import urlparse
from flask import Flask, request, jsonify, send_from_directory
import yt_dlp
import static_ffmpeg

# Rend ffmpeg et deno (nécessaire pour YouTube) visibles par yt-dlp
os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"]
static_ffmpeg.add_paths()

BASE = Path(__file__).parent
DOSSIER = BASE / "Telechargements"
DOSSIER.mkdir(exist_ok=True)
app = Flask(__name__)
taches = {}
SITES = ("youtube.com", "youtu.be", "tiktok.com")
AUDIO = {"wav": "0", "flac": "0", "mp3": "320", "m4a": "0"}

def lien_valide(url):
    u = urlparse(url)
    if u.scheme not in ("http", "https"):
        return False
    h = (u.hostname or "").lower()
    return any(h == s or h.endswith("." + s) for s in SITES)

def telecharger(tid, url, fmt, qualite):
    t = taches[tid]
    def suivi(d):
        if d["status"] == "downloading":
            t["etat"] = "telechargement"
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                t["pct"] = min(100, max(0, int(d["downloaded_bytes"] * 100 / total)))
        elif d["status"] == "finished":
            t["etat"] = "conversion"
    opts = {
        "outtmpl": str(DOSSIER / "%(title).80B [%(id)s].%(ext)s"),
        "noplaylist": True,
        "progress_hooks": [suivi],
        "windowsfilenames": True,
    }
    sans = "[format_id!=download][format_note!*=?watermark]"
    if fmt == "video":
        opts["format"] = f"bv*{sans}+ba/b{sans}"
        opts["merge_output_format"] = "mp4"
        opts["format_sort"] = (["res", "fps"] if qualite == "max"
                               else [f"res:{qualite}", "vcodec:h264", "acodec:aac"])
    else:
        opts["format"] = f"ba{sans}/b{sans}"
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio",
                                   "preferredcodec": fmt,
                                   "preferredquality": AUDIO[fmt]}]
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            req = info.get("requested_downloads") or []
            chemin = req[0].get("filepath") if req else (info.get("filepath") or ydl.prepare_filename(info))
        t["fichier"] = Path(chemin).name
        t["etat"] = "fini"
    except Exception as e:
        t["erreur"] = re.sub(r"\x1b\[[0-9;]*m", "", str(e))[:300]
        t["etat"] = "erreur"

@app.get("/")
def accueil():
    return send_from_directory(BASE, "index.html")

@app.post("/lancer")
def lancer():
    if not request.is_json:  # JSON obligatoire : bloque les envois d'autres sites
        return jsonify(erreur="Requête JSON obligatoire."), 415
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return jsonify(erreur="Requête invalide."), 400
    url, fmt, q = (d.get("url") or "").strip(), d.get("format"), d.get("qualite")
    if not lien_valide(url):
        return jsonify(erreur="Colle un lien YouTube ou TikTok complet."), 400
    if fmt != "video" and fmt not in AUDIO:
        return jsonify(erreur="Format inconnu."), 400
    if q not in ("max", "1080", "720"):
        q = "1080"
    tid = uuid.uuid4().hex
    taches[tid] = {"etat": "telechargement", "pct": 0}
    threading.Thread(target=telecharger, args=(tid, url, fmt, q), daemon=True).start()
    return jsonify(id=tid)

@app.get("/etat/<tid>")
def etat(tid):
    return jsonify(taches.get(tid, {"etat": "erreur", "erreur": "Tâche introuvable."}))

@app.get("/fichier/<path:nom>")
def fichier(nom):
    return send_from_directory(DOSSIER, nom, as_attachment=True)

@app.post("/ouvrir")
def ouvrir():
    if not request.is_json:
        return jsonify(erreur="Requête JSON obligatoire."), 415
    if os.name == "nt":
        os.startfile(DOSSIER)
    return jsonify(ok=True)

if __name__ == "__main__":
    threading.Timer(1.2, webbrowser.open, ["http://127.0.0.1:5000"]).start()
    app.run("127.0.0.1", 5000)
