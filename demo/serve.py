# Demo page for the scan API, so a demo needs no copy-pasted curl commands.
#
#   python demo/serve.py              opens http://127.0.0.1:8000
#   python demo/serve.py --url http://1.2.3.4:8080   (otherwise the URL saved by lab_start.sh / lab_url.sh)
#
# Why a small server instead of just opening index.html: the API container doesn't send CORS
# headers, so a browser would block a page from another origin from calling it. This server
# serves the page and forwards /api/... to the API, so the browser only ever talks to localhost.
# It only listens on 127.0.0.1 (this computer). Python standard library only.
import argparse
import json
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
URL_FILE = ROOT / "scripts" / ".api_url"
SAMPLES = ROOT / "data" / "samples"
MAX_BODY = 8 * 1024 * 1024  # same limit as src/server.py

ap = argparse.ArgumentParser(description="BrAIlliant scan API demo page")
ap.add_argument("--url", help="API URL, e.g. http://1.2.3.4:8080 (default: scripts/.api_url)")
ap.add_argument("--port", type=int, default=8000)
ap.add_argument("--no-open", action="store_true", help="don't open the browser")
ARGS = ap.parse_args()


def api_base():
    """Read the URL on every request, so lab_start.sh's new address is picked up without a restart."""
    if ARGS.url:
        return ARGS.url.strip().rstrip("/")
    try:
        return URL_FILE.read_text().strip().rstrip("/")
    except FileNotFoundError:
        return ""


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(HERE), **kwargs)

    # ---------- forwarding /api/... to the scan API ----------

    def _proxy(self, method):
        base = api_base()
        if not base:
            return self._json(503, {"error": "No API URL. Start the container with scripts/lab_start.sh "
                                             "or run: python demo/serve.py --url http://IP:8080"})
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self._json(413, {"error": "Request too big"})
        body = self.rfile.read(length) if length else None
        headers = {"Content-Type": "application/json"} if body else {}
        req = urllib.request.Request(base + self.path[len("/api"):], data=body,
                                     method=method, headers=headers)
        start = time.time()
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                status, data = res.status, res.read()
        except urllib.error.HTTPError as e:
            status, data = e.code, e.read()
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, "reason", e)
            return self._json(502, {"error": f"Can't reach the API at {base} ({reason}). "
                                             "Is the lab started and the container running?"}, base)
        print(f"{method} {self.path[len('/api'):]} -> {status} ({(time.time() - start) * 1000:.0f} ms)",
              flush=True)
        self._send(status, data, "application/json", base)

    def _json(self, status, obj, base=""):
        self._send(status, json.dumps(obj).encode(), "application/json", base)

    def _send(self, status, data, ctype, base=""):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if base:
            self.send_header("X-Api-Url", base)  # the page shows which API it is talking to
        self.end_headers()
        self.wfile.write(data)

    # ---------- routes ----------

    def do_GET(self):
        if self.path.startswith("/api/"):
            return self._proxy("GET")
        if self.path.startswith("/samples/"):  # the sample photos in data/samples
            f = SAMPLES / Path(self.path[len("/samples/"):]).name
            if f.suffix.lower() in (".png", ".jpg", ".jpeg") and f.is_file():
                return self._send(200, f.read_bytes(), "image/png" if f.suffix.lower() == ".png" else "image/jpeg")
            return self._json(404, {"error": "No such sample"})
        if self.path not in ("/", "/index.html"):
            return self._json(404, {"error": "Not found"})
        return super().do_GET()

    def do_POST(self):
        self._proxy("POST") if self.path.startswith("/api/") else self._json(404, {"error": "Not found"})

    def do_PUT(self):
        self._proxy("PUT") if self.path.startswith("/api/") else self._json(404, {"error": "Not found"})

    def do_DELETE(self):
        self._proxy("DELETE") if self.path.startswith("/api/") else self._json(404, {"error": "Not found"})

    def log_message(self, fmt, *args):  # API calls are printed in _proxy, page loads aren't interesting
        pass


if __name__ == "__main__":
    local = f"http://127.0.0.1:{ARGS.port}"
    server = ThreadingHTTPServer(("127.0.0.1", ARGS.port), Handler)
    print(f"Demo page: {local}")
    print(f"API:       {api_base() or '(none yet, start the container first)'}")
    print("Stop with Ctrl+C")
    if not ARGS.no_open:
        webbrowser.open(local)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
