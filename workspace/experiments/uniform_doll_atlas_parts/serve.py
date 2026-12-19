"""Loopback only. Read SDK files directly. Substitute local Three import URLs only."""
import os, mimetypes
from pathlib import Path
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from urllib.parse import urlsplit
D=Path(__file__).resolve().parent
SDK=Path(os.environ['CROCHET_3D_PREVIEW_DIR']).resolve()
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path=urlsplit(self.path).path
        root=self.server.root
        if path.startswith('/src/'):root=SDK
        elif path.startswith('/vendor/'):root=D.parents[2]/'frontend'
        elif path.startswith(('/shots/','/control/')):pass
        elif path not in ('/','/workshop','/atlas.cro3d','/report.json','/inspect.js','/review.js','/uniform.cro3d','/metrics.json','/changes.json','/regression.json','/favicon.svg','/verify.json'):return self.send_error(404)
        if path=='/favicon.svg':root=SDK
        file=(root/('index.html' if path=='/' else path[1:])).resolve()
        if not file.is_relative_to(root.resolve()):return self.send_error(403)
        if path=='/workshop':
            html=(SDK/'index.html').read_text('utf8')
            data=html.replace('https://cdn.jsdelivr.net/npm/three@0.169.0/build/','/vendor/three/').replace('https://cdn.jsdelivr.net/npm/three@0.169.0/examples/jsm/','/vendor/three/addons/').replace('</body>','<script type="module" src="/'+('inspect' if root==D else 'review')+'.js"></script></body>').encode()
            mime='text/html'
        elif file.is_file():
            data=file.read_bytes()
            mime='text/javascript' if file.suffix=='.js' else mimetypes.guess_type(file)[0] or 'application/octet-stream'
        else:return self.send_error(404)
        self.send_response(200)
        if file.suffix=='.cro3d':self.send_header('Content-Disposition','attachment; filename="'+file.name+'"')
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(data)
    def log_message(self,*args):pass
def server(assembled=False):
    port=int(os.getenv("UNIFORM_PORT","21957") if assembled else os.getenv("ATLAS_PORT","21956"))
    srv=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    srv.root=D/"assembled" if assembled else D
    print(f"http://127.0.0.1:{port}/",flush=True)
    return srv
