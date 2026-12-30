"""nambu-simulator の app/drinks.js が描く自動販売機の正面を、PNG にして assets/ に書き出す。

python -I scripts/export_vending.py ../nambu-simulator/app/drinks.js assets
http://127.0.0.1:8791/ を開くと書き出して、終了する。
"""
import base64
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

source, out = Path(sys.argv[1]).read_text(encoding="utf-8"), Path(sys.argv[2])
drawing = source[source.index('/** 角の丸い四角'):source.index('/** JR の駅の機械の側面')]
PAGE = """<!doctype html><meta charset="utf-8"><title>vending</title><script type="module">
const TEAL = "#0f7487";
function panel(width, height, left, draw) {
  const c = Object.assign(document.createElement("canvas"), { width, height });
  draw(c.getContext("2d"));
  return c;
}
""" + drawing + """
const faces = { station,
  red: plain({ coat: "#cf1f1c", edge: "#a51614", poster: "#e23a2e", dial: true }),
  blue: plain({ coat: "#2a35a8", edge: "#1d2680", poster: "#c62a25", dial: false }) };
await fetch("/", { method: "POST", body: JSON.stringify(Object.fromEntries(Object.entries(faces).map(([k, c]) => [k, c.toDataURL()]))) });
document.title = "done";
</script>"""
done = []


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE.encode())

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        for name in ("station", "red", "blue"):
            (out / f"vending_{name}.png").write_bytes(base64.b64decode(data[name].split(",", 1)[1]))
        self.send_response(204)
        self.end_headers()
        done.append(True)


server = HTTPServer(("127.0.0.1", 8791), Handler)
while not done:
    server.handle_request()
print("書き出しました")
