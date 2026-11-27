"""python -m arranger            — запустить локальный веб-интерфейс
python -m arranger export ...  — экспорт из командной строки"""
from __future__ import annotations

import argparse
from pathlib import Path

from .arrange import arrange
from .export import write_dir
from .instruments import ORDER, PRESETS
from .server import serve


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m arranger", description="Прототип аранжировщика для духового состава")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("serve", help="веб-интерфейс (по умолчанию)")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--no-browser", action="store_true")
    e = sub.add_parser("export", help="сохранить партитуру и партии в папку")
    e.add_argument("--style", choices=["swing", "funk"], default="swing")
    e.add_argument("--preset", choices=sorted(PRESETS), default="sirena")
    e.add_argument("--lineup", help=f"id через запятую из: {','.join(ORDER)}")
    e.add_argument("--chords", help="16 тактов через «|», например 'Bb6|Gm7|...'")
    e.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.cmd == "export":
        lineup = a.lineup.split(",") if a.lineup else PRESETS[a.preset]["lineup"]
        chords = [c.strip() for c in a.chords.split("|")] if a.chords else None
        arr = arrange(chords, a.style, lineup)
        for w in arr.warnings:
            print("!", w)
        for f in write_dir(arr, a.out):
            print(f)
        return
    serve(getattr(a, "host", "127.0.0.1"), getattr(a, "port", 8000), not getattr(a, "no_browser", False))


if __name__ == "__main__":
    main()
