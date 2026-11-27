"""Пакетный экспорт: партитура и партии в MusicXML и PDF, MIDI, всё в одном ZIP."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

from . import song as S
from .arrange import STYLES, Arrangement
from .musicxml import part_xml, score_xml
from .pdf import part_pdf, score_pdf
from .playback import midi_file


def slug(arr: Arrangement) -> str:
    return f"Sirenevyi_blues_{arr.style}"


def part_file(arr: Arrangement, pid: str) -> str:
    idx = [p.id for p in arr.parts].index(pid) + 1
    return f"{idx:02d}_{arr.part(pid).inst.file_name}"


README = """Сиреневый блюз — экспорт прототипа аранжировщика
Стиль: {style}. Состав: {lineup}. Мелодия: {melody}.

score.musicxml — полная партитура (MusicXML 3.1, ноты в строе инструментов + <transpose>).
  Sibelius: File > Open > score.musicxml, в диалоге импорта оставить сопоставление инструментов,
  затем File > Save (сохранится .sib). Партии Sibelius создаёт сам (Parts), многотактовые паузы
  в них собираются автоматически.
parts/*.musicxml — каждая партия отдельно, с отмеченными многотактовыми паузами.
score.pdf — полная партитура (transposed score). parts/*.pdf — партии выбранного состава.
arrangement.mid — звучащий вариант (со свингом), для DAW.
"""


def bundle(arr: Arrangement) -> bytes:
    buf = io.BytesIO()
    base = slug(arr)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{base}/README.txt", README.format(
            style=STYLES[arr.style]["name"], lineup=", ".join(p.inst.name for p in arr.parts),
            melody=arr.melody_part.inst.name))
        z.writestr(f"{base}/score.musicxml", score_xml(arr))
        z.writestr(f"{base}/score.pdf", score_pdf(arr))
        z.writestr(f"{base}/arrangement.mid", midi_file(arr))
        for p in arr.parts:
            name = part_file(arr, p.id)
            z.writestr(f"{base}/parts/{name}.musicxml", part_xml(arr, p.id))
            z.writestr(f"{base}/parts/{name}.pdf", part_pdf(arr, p.id))
    return buf.getvalue()


def write_dir(arr: Arrangement, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    (out / "parts").mkdir(exist_ok=True)
    files = {
        out / "score.musicxml": score_xml(arr),
        out / "score.pdf": score_pdf(arr),
        out / "arrangement.mid": midi_file(arr),
    }
    for p in arr.parts:
        name = part_file(arr, p.id)
        files[out / "parts" / f"{name}.musicxml"] = part_xml(arr, p.id)
        files[out / "parts" / f"{name}.pdf"] = part_pdf(arr, p.id)
    for path, data in files.items():
        path.write_bytes(data)
    (out / "README.txt").write_text(README.format(
        style=STYLES[arr.style]["name"], lineup=", ".join(p.inst.name for p in arr.parts),
        melody=arr.melody_part.inst.name), encoding="utf-8")
    return sorted(files)


def safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", s)


__all__ = ["bundle", "write_dir", "part_file", "slug", "S"]
