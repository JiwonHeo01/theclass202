"""로컬 확인용 서버: python web/dev_server.py  →  http://localhost:8766
환경변수 DATABASE_URL 은 db/.env 에서 읽고, DASHBOARD_PASSWORD 는 실행할 때 직접 넣는다."""
import importlib.util, os
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).parent
load_dotenv(ROOT.parent / "db" / ".env")
spec = importlib.util.spec_from_file_location("data", ROOT / "api" / "data.py")
api = importlib.util.module_from_spec(spec); spec.loader.exec_module(api)


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT), **k)

    def _api(self, m):
        n = int(self.headers.get("content-length") or 0)
        st, hd, out = api.handle(m, self.path, {k.lower(): v for k, v in self.headers.items()}, self.rfile.read(n) if n else b"")
        self.send_response(st)
        for k, v in hd: self.send_header(k, v)
        self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)

    def do_GET(self):
        if self.path.startswith("/api/"): return self._api("GET")
        if self.path.startswith(("/api", "/dev_server")): return self.send_error(404)
        super().do_GET()

    def do_POST(self):
        self._api("POST") if self.path.startswith("/api/") else self.send_error(404)


ThreadingHTTPServer(("127.0.0.1", 8766), H).serve_forever()
