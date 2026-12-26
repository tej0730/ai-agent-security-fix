"""Attack Arena: a tiny local web server. One page, the real assistant behind it.

Run from the repository folder:
    python arena/server.py
then open http://127.0.0.1:8765 in your browser. It uses only Python's own
libraries, so there is nothing to install. It listens on this computer only.
"""

import io
import json
import subprocess
import sys
import tarfile
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ARENA = Path(__file__).resolve().parent
ROOT = ARENA.parent
PORT = 8765

sys.path.insert(0, str(ARENA))
from presets import PRESETS  # noqa: E402


def original_folder():
    """Read the very first commit (the weak build v0.3) out of git into a temp folder.

    Git is only read, never changed. Returns None if the history is not there.
    """
    try:
        first = subprocess.run(
            ["git", "rev-list", "--max-parents=0", "HEAD"], capture_output=True, text=True, cwd=ROOT, check=True
        ).stdout.split()[-1]
        archive = subprocess.run(
            ["git", "archive", first, "assistant"], capture_output=True, cwd=ROOT, check=True
        ).stdout
        folder = Path(tempfile.mkdtemp(prefix="arena-v03-"))
        tarfile.open(fileobj=io.BytesIO(archive)).extractall(folder)
        return folder
    except (OSError, subprocess.CalledProcessError, IndexError):
        return None


V03 = original_folder()


def run_engine(payload, version="fixed"):
    """Run one request through the assistant in its own process: today's code, or the original v0.3."""
    folder = V03 if version == "v0.3" else ROOT
    if folder is None:
        raise RuntimeError("the original v0.3 could not be read from git history")
    done = subprocess.run(
        [sys.executable, str(ARENA / "engine.py")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=folder,
        timeout=20,
    )
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip().splitlines()[-1] if done.stderr else "the engine failed")
    return json.loads(done.stdout)


class Arena(BaseHTTPRequestHandler):
    def send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            body = (ARENA / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/presets":
            self.send_json(PRESETS)
        else:
            self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        if self.path != "/api/run":
            return self.send_json({"error": "not found"}, 404)
        try:
            payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            self.send_json(run_engine(payload, payload.get("version", "fixed")))
        except Exception as problem:  # show the problem on the page instead of a blank screen
            self.send_json({"error": str(problem)}, 400)

    def log_message(self, *args):
        pass  # keep the terminal quiet


if __name__ == "__main__":
    print(f"Attack Arena is running. Open http://127.0.0.1:{PORT} in your browser. Press Ctrl+C to stop.")
    HTTPServer(("127.0.0.1", PORT), Arena).serve_forever()
