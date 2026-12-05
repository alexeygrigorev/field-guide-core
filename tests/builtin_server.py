"""Local stand-in for Built In: two listing pages per search plus the job detail fixtures."""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

FIXTURES = Path(__file__).parent / "fixtures" / "builtin"
JOBS = {  # id -> (title, company, location)
    "7208603": ("AI Data Engineer", "C the Signs", "USA"),
    "7829276": ("AI Data Engineer", "Convatec", "London, GBR"),
}


def card(base: str, job_id: str) -> str:
    title, company, location = JOBS[job_id]
    return f"""
<div id="job-card-{job_id}"><h2><a href="{base}/job/data-engineer/{job_id}">{title}</a></h2>
<a href="/company/x"><img alt="{company} Logo"></a>
<div><i class="fa-location-dot"></i><span>{location}</span></div>
<div><i class="fa-house-building"></i><span>Hybrid</span></div>
<div><i class="fa-trophy"></i><span>Senior level</span></div></div>"""


def make_handler(refuse_after: int | None = None):
    state = {"requests": []}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            state["requests"].append(self.path)
            if refuse_after is not None and len(state["requests"]) > refuse_after:
                self.send_response(429)
                self.end_headers()
                return
            url = urlparse(self.path)
            base = f"http://127.0.0.1:{self.server.server_port}"
            if url.path.startswith("/job/"):
                body = (FIXTURES / "jobs" / f"{url.path.rsplit('/', 1)[-1]}.html").read_text(encoding="utf-8")
            else:
                page = int(parse_qs(url.query).get("page", ["1"])[0])
                job_id = list(JOBS)[page - 1] if page <= len(JOBS) else None
                pager = '<a href="?page=1">1</a><a href="?page=2">2</a>'
                body = f"<html><body>{pager}{card(base, job_id) if job_id else ''}</body></html>"
            data = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return Handler, state


class BuiltInStub:
    def __init__(self, refuse_after: int | None = None):
        handler, self.state = make_handler(refuse_after)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
