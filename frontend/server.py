from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import json

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(Path(__file__).parent), **kwargs)

    def do_GET(self):
        if urlsplit(self.path).path == '/proxy':
            self.proxy()
        else:
            super().do_GET()

    def do_POST(self):
        self.proxy()

    def proxy(self):
        try:
            if urlsplit(self.path).path != '/proxy':
                raise ValueError('Invalid proxy path')
            q = parse_qs(urlsplit(self.path).query)
            base, path = q['base'][0].rstrip('/'), q['path'][0]
            u = urlsplit(base)
            if u.scheme not in ('http', 'https') or not u.netloc or u.username or u.password or u.query or u.fragment:
                raise ValueError('Invalid API URL')
            if not (path == '/equipment' or path.startswith(('/equipment?', '/equipment/', '/reservations/')) or path == '/reservations'):
                raise ValueError('Invalid endpoint')
            size = int(self.headers.get('Content-Length', 0))
            if not 0 <= size <= 25 * 1024 * 1024:
                raise ValueError('Request too large')
            body = self.rfile.read(size) if size else None
            headers = {k: self.headers[k] for k in ('Content-Type', 'Authorization') if k in self.headers}
            req = Request(base + path, data=body, headers=headers, method=self.command)
            try:
                response = urlopen(req, timeout=60)
            except HTTPError as exc:
                response = exc
            with response:
                status, content = response.code, response.read()
            try:
                json.loads(content)
            except ValueError:
                content = json.dumps({'detail': content.decode(errors='replace')[:1000]}).encode()
        except Exception as exc:
            status, content = 502, json.dumps({'detail': str(exc)}).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(content)

if __name__ == '__main__':
    print('Frontend: http://127.0.0.1:8000')
    ThreadingHTTPServer(('127.0.0.1', 8000), Handler).serve_forever()
