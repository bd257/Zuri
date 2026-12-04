# Zuri

Paste a link, choose video or audio, download. Works on mobile and PC.
Python (Flask + yt-dlp) backend with a single-page frontend in `static/index.html`.

## Host it free (code on GitHub, runs on Render)
1. Create a GitHub repository and upload all these files.
2. Go to render.com, sign in with GitHub, choose New > Web Service, pick your repo.
3. Set Runtime to Docker and Instance type to Free, then Deploy.
4. Open the URL Render gives you.

## Notes
- GitHub Pages alone cannot run this. It needs a server (step 2).
- Free servers sleep when idle, so the first load can take about a minute.
- YouTube often blocks datacenter IPs. If you see a bot or login error, export a
  cookies.txt from your browser, upload it as a Render Secret File and set the
  environment variable COOKIES_FILE=/etc/secrets/cookies.txt
- To get fixes for broken sites, redeploy now and then so yt-dlp updates.
- Environment variables (optional): MAX_SECONDS, MAX_MB, MAX_ACTIVE_PER_IP.
- Only download content you own or have permission to save.
- License: GPL-3.0 (interface inspired by Seal, github.com/JunkFood02/Seal).
