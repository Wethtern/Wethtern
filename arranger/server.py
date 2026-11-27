"""Локальный веб-сервер прототипа: http://127.0.0.1:8000"""
from __future__ import annotations

import json
import mimetypes
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import song as S
from .arrange import ROLE_NAMES, STYLES, ArrangeError, arrange
from .export import bundle, part_file, slug
from .instruments import INSTRUMENTS, PRESETS
from .musicxml import part_xml, score_xml
from .pdf import part_pdf, score_pdf
from .playback import midi_file, performance
from .theory import pretty

WEB = Path(__file__).parent / "web"


def config() -> dict:
    return {
        "title": S.TITLE, "subtitle": S.SUBTITLE, "bars": S.BARS,
        "defaultChords": S.DEFAULT_CHORDS, "rehearsal": S.REHEARSAL,
        "styles": {k: {"name": v["name"], "tempo": v["tempo"]} for k, v in STYLES.items()},
        "instruments": [{"id": i.id, "name": i.name, "transposition": i.transposition_label,
                         "clef": i.clef} for i in INSTRUMENTS],
        "presets": PRESETS,
        "melodyBars": melody_bars(),
    }


def melody_bars() -> list[str]:
    out = [[] for _ in range(S.BARS)]
    for n in S.melody():
        if n.pitch is not None:
            out[n.start // S.BAR_LEN].append(pretty(n.pitch.name[:-1]))
    return [" ".join(x) for x in out]


def arrange_payload(body: dict):
    return arrange(body.get("chords"), body.get("style", "swing"), body.get("lineup"))


def arrangement_json(arr) -> dict:
    return {
        "ok": True, "style": arr.style, "tempo": arr.tempo, "warnings": arr.warnings,
        "chords": arr.chord_text, "chordsPretty": [pretty(c) for c in arr.chord_text],
        "roles": [{"id": p.id, "name": p.inst.name, "role": p.role, "roleName": ROLE_NAMES[p.role]}
                  for p in arr.parts],
        "melodyPart": arr.melody_part.id,
        "performance": performance(arr),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "ArrangerPrototype/1.0"

    def log_message(self, fmt, *args):  # тише в консоли
        pass

    def _send(self, code: int, data: bytes, ctype: str, filename: str | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/api/config":
            return self._json(config())
        name = "index.html" if url.path in ("/", "") else url.path.lstrip("/")
        f = (WEB / name).resolve()
        if WEB.resolve() not in f.parents or not f.is_file():
            return self._send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or f.suffix == ".js":
            ctype += "; charset=utf-8"
        return self._send(200, f.read_bytes(), ctype)

    def do_POST(self):
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            arr = arrange_payload(body)
        except (ArrangeError, ValueError) as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        if url.path == "/api/arrange":
            return self._json(arrangement_json(arr))
        if url.path == "/api/export":
            q = parse_qs(url.query)
            kind = q.get("kind", ["zip"])[0]
            pid = q.get("part", [None])[0]
            if pid and pid not in [p.id for p in arr.parts]:
                return self._json({"ok": False, "error": "Этой партии нет в выбранном составе"}, 400)
            base = slug(arr)
            if kind == "score-xml":
                return self._send(200, score_xml(arr), "application/vnd.recordare.musicxml+xml", f"{base}_score.musicxml")
            if kind == "part-xml":
                return self._send(200, part_xml(arr, pid), "application/vnd.recordare.musicxml+xml",
                                  f"{base}_{part_file(arr, pid)}.musicxml")
            if kind == "score-pdf":
                return self._send(200, score_pdf(arr), "application/pdf", f"{base}_score.pdf")
            if kind == "part-pdf":
                return self._send(200, part_pdf(arr, pid), "application/pdf", f"{base}_{part_file(arr, pid)}.pdf")
            if kind == "midi":
                return self._send(200, midi_file(arr), "audio/midi", f"{base}.mid")
            if kind == "zip":
                return self._send(200, bundle(arr), "application/zip", f"{base}.zip")
            return self._json({"ok": False, "error": f"Неизвестный тип экспорта {kind}"}, 400)
        return self._json({"ok": False, "error": "not found"}, 404)


def serve(host="127.0.0.1", port=8000, open_browser=True):
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}/"
    print(f"Аранжировщик запущен: {url}  (Ctrl+C — остановить)")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
