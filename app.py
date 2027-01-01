import os, sys, re, time, uuid, threading, webbrowser
from pathlib import Path
from urllib.parse import urlparse
from flask import Flask, request, jsonify, send_from_directory

import yt_dlp

# Rend ffmpeg et deno (nécessaire pour YouTube) visibles par yt-dlp (Windows local)
os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"]
try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
except ImportError:
    pass

BASE = Path(__file__).parent
DOSSIER = Path(os.environ.get("DOWNLOAD_DIR") or (BASE / "Telechargements"))
DOSSIER.mkdir(parents=True, exist_ok=True)

AUTO_CLEANUP = os.environ.get("AUTO_CLEANUP") == "1"
ALLOW_CORS = os.environ.get("ALLOW_CORS") == "1"
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
MAX_FILESIZE = os.environ.get("MAX_FILESIZE", "").strip()
TTL_SECONDES = int(os.environ.get("FILE_TTL_SECONDS", "1800"))

app = Flask(__name__)
taches = {}
verrou = threading.Lock()
SITES = ("youtube.com", "youtu.be", "tiktok.com")
AUDIO = {"wav": "0", "flac": "0", "mp3": "320", "m4a": "0"}

@app.after_request
def ajouter_cors(resp):
    if ALLOW_CORS:
        resp.headers["Access-Control-Allow-Origin"] = ALLOWED_ORIGIN
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp

def nettoyer():
    if not AUTO_CLEANUP:
        return
    limite = time.time() - TTL_SECONDES
    with verrou:
        for tid in [k for k, v in taches.items() if v.get("ts", 0) < limite and v.get("etat") in ("fini", "erreur")]:
            taches.pop(tid, None)
    for f in DOSSIER.iterdir():
        try:
            if f.is_file() and f.stat().st_mtime < limite:
                f.unlink()
        except OSError:
            pass

def lien_valide(url):
    u = urlparse(url)
    if u.scheme not in ("http", "https"):
        return False
    h = (u.hostname or "").lower()
    return any(h == s or h.endswith("." + s) for s in SITES)

def telecharger(tid, url, fmt, qualite):
    with verrou:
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
        "socket_timeout": 30,
    }
    if MAX_FILESIZE:
        limite_taille = yt_dlp.utils.parse_filesize(MAX_FILESIZE)
        if limite_taille:
            opts["max_filesize"] = limite_taille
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
        t["ts"] = time.time()
        t["etat"] = "fini"
    except Exception as e:
        t["erreur"] = re.sub(r"\x1b\[[0-9;]*m", "", str(e))[:300]
        t["ts"] = time.time()
        t["etat"] = "erreur"

@app.get("/")
def accueil():
    return send_from_directory(BASE, "index.html")

@app.get("/health")
def health():
    return jsonify(ok=True)

@app.route("/apercu", methods=["POST", "OPTIONS"])
def apercu():
    if request.method == "OPTIONS":
        return ("", 204)
    if not request.is_json:
        return jsonify(erreur="Requête JSON obligatoire."), 415
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return jsonify(erreur="Requête invalide."), 400
    url = (d.get("url") or "").strip()
    if not lien_valide(url):
        return jsonify(erreur="Lien non pris en charge."), 400
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "socket_timeout": 15,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        image = info.get("thumbnail") or ""
        if urlparse(image).scheme not in ("http", "https"):
            image = ""
        return jsonify(
            titre=info.get("title") or "",
            auteur=info.get("uploader") or info.get("channel") or "",
            duree=info.get("duration") or 0,
            image=image,
        )
    except Exception as e:
        return jsonify(erreur=re.sub(r"\x1b\[[0-9;]*m", "", str(e))[:200]), 400

@app.route("/lancer", methods=["POST", "OPTIONS"])
def lancer():
    if request.method == "OPTIONS":
        return ("", 204)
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
    nettoyer()
    tid = uuid.uuid4().hex
    with verrou:
        taches[tid] = {"etat": "telechargement", "pct": 0, "ts": time.time()}
    threading.Thread(target=telecharger, args=(tid, url, fmt, q), daemon=True).start()
    return jsonify(id=tid)

@app.get("/etat/<tid>")
def etat(tid):
    with verrou:
        t = taches.get(tid)
    return jsonify(t if t else {"etat": "erreur", "erreur": "Tâche introuvable."})

@app.get("/fichier/<path:nom>")
def fichier(nom):
    return send_from_directory(DOSSIER, nom, as_attachment=True)

@app.route("/ouvrir", methods=["POST", "OPTIONS"])
def ouvrir():
    if request.method == "OPTIONS":
        return ("", 204)
    if not request.is_json:
        return jsonify(erreur="Requête JSON obligatoire."), 415
    if os.name == "nt":
        os.startfile(DOSSIER)
    return jsonify(ok=True)

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    if host == "127.0.0.1" and not os.environ.get("NO_BROWSER"):
        threading.Timer(1.2, webbrowser.open, [f"http://127.0.0.1:{port}"]).start()
    app.run(host, port)
