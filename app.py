import os, uuid, time, shutil, socket, threading, ipaddress, tempfile
from urllib.parse import urlparse
from flask import Flask, request, jsonify, send_file, send_from_directory
import yt_dlp

app = Flask(__name__, static_folder="static")
BASE = tempfile.mkdtemp(prefix="zuri_")
JOBS, LOCK = {}, threading.Lock()
MAX_SECONDS = int(os.environ.get("MAX_SECONDS", 3600))      # longest video allowed
MAX_MB = int(os.environ.get("MAX_MB", 700))                  # biggest file allowed
MAX_ACTIVE = int(os.environ.get("MAX_ACTIVE_PER_IP", 2))     # parallel jobs per visitor
TTL = 1800                                                   # files are deleted after 30 min
COOKIES = os.environ.get("COOKIES_FILE")                     # optional cookies.txt path


def client_ip():
    return (request.headers.get("X-Forwarded-For") or request.remote_addr or "?").split(",")[0].strip()


def safe_url(url):
    """Only public http(s) links; blocks localhost and private networks."""
    try:
        p = urlparse(url)
        if p.scheme not in ("http", "https") or not p.hostname:
            return False
        for info in socket.getaddrinfo(p.hostname, None):
            if not ipaddress.ip_address(info[4][0]).is_global:
                return False
        return True
    except Exception:
        return False


def build_opts(kind, quality, outdir, hook):
    o = {
        "outtmpl": os.path.join(outdir, "%(title).80B.%(ext)s"),
        "noplaylist": True, "quiet": True, "no_warnings": True,
        "restrictfilenames": True, "progress_hooks": [hook],
        "max_filesize": MAX_MB * 1024 * 1024,
        "match_filter": yt_dlp.utils.match_filter_func(f"duration <=? {MAX_SECONDS} & !is_live"),
        "js_runtimes": {"node": {}, "deno": {}},
    }
    if COOKIES and os.path.exists(COOKIES):
        o["cookiefile"] = COOKIES
    if kind == "audio":
        codec = "m4a" if quality == "M4A" else "mp3"
        o["format"] = "bestaudio/best"
        o["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": codec, "preferredquality": "192"}]
    else:
        h = quality.rstrip("p")
        if h.isdigit():
            o["format"] = (f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/b[height<={h}][ext=mp4]/"
                           f"bv*[height<={h}]+ba/b[height<={h}]/b")
        else:
            o["format"] = "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b"
        o["merge_output_format"] = "mp4"
    return o


def run(job, url, kind, quality):
    def hook(d):
        t = (d.get("info_dict") or {}).get("title")
        if t:
            job["title"] = t
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                job["percent"] = max(job["percent"], min(99, d["downloaded_bytes"] * 100 / total))
            job["state"] = "downloading"
        elif d["status"] == "finished":
            job["state"] = "processing"
    try:
        with yt_dlp.YoutubeDL(build_opts(kind, quality, job["dir"], hook)) as y:
            info = y.extract_info(url, download=True)
            job["title"] = (info or {}).get("title", job["title"])
        files = [os.path.join(job["dir"], f) for f in os.listdir(job["dir"])]
        files = [f for f in files if not f.endswith((".part", ".ytdl"))]
        if not files:
            raise RuntimeError("No file was produced (video may be too long or too large).")
        job.update(file=max(files, key=os.path.getsize), percent=100, state="done")
    except Exception as e:
        msg = str(e).replace("ERROR: ", "")
        if "Sign in" in msg or "bot" in msg:
            msg = "This site asked for a login or bot check. Try another link."
        job.update(state="error", error=msg[:300])


@app.post("/api/start")
def start():
    d = request.get_json(silent=True) or {}
    url, kind, quality = (d.get("url") or "").strip(), d.get("type", "video"), str(d.get("quality", "Best"))
    if not safe_url(url):
        return jsonify(error="Enter a valid public link starting with https://"), 400
    ip = client_ip()
    with LOCK:
        active = sum(1 for j in JOBS.values() if j["ip"] == ip and j["state"] in ("queued", "downloading", "processing"))
        if active >= MAX_ACTIVE:
            return jsonify(error="Too many active downloads. Wait for one to finish."), 429
        jid = uuid.uuid4().hex[:12]
        outdir = os.path.join(BASE, jid)
        os.makedirs(outdir)
        job = dict(id=jid, ip=ip, dir=outdir, state="queued", percent=0, title="", error="", file=None, t=time.time())
        JOBS[jid] = job
    threading.Thread(target=run, args=(job, url, "audio" if kind == "audio" else "video", quality), daemon=True).start()
    return jsonify(id=jid)


@app.get("/api/status/<jid>")
def status(jid):
    j = JOBS.get(jid)
    if not j:
        return jsonify(error="Expired"), 404
    return jsonify(state=j["state"], percent=round(j["percent"]), title=j["title"], error=j["error"])


@app.get("/api/file/<jid>")
def file(jid):
    j = JOBS.get(jid)
    if not j or j["state"] != "done" or not j["file"] or not os.path.exists(j["file"]):
        return jsonify(error="File not ready or expired"), 404
    return send_file(j["file"], as_attachment=True, download_name=os.path.basename(j["file"]))


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


def cleaner():
    while True:
        time.sleep(60)
        with LOCK:
            for jid in [k for k, j in JOBS.items() if time.time() - j["t"] > TTL]:
                shutil.rmtree(JOBS[jid]["dir"], ignore_errors=True)
                del JOBS[jid]


threading.Thread(target=cleaner, daemon=True).start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
