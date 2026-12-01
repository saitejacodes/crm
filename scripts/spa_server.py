"""Serves a built web app folder on 127.0.0.1:5198, sending unknown paths to index.html. Used by owner_guide_screens.mjs."""
import http.server, os, sys
root = sys.argv[1]
class S(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k): super().__init__(*a, directory=root, **k)
    def log_message(self, *a): pass
    def send_head(self):
        if not os.path.exists(self.translate_path(self.path)): self.path = "/index.html"
        return super().send_head()
http.server.ThreadingHTTPServer(("127.0.0.1", 5198), S).serve_forever()
