"""Поиск шрифтов: текстовый (с кириллицей) и музыкальный (для ключей). Работает на Linux/macOS/Windows."""
from __future__ import annotations

import os
import struct
from functools import lru_cache
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont, TTFontFile

HERE = Path(__file__).parent

TEXT_CANDIDATES = [
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/freefont/FreeSans.ttf", "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf"),
]
# Шрифты с блоком «Musical Symbols» (U+1D11E скрипичный, U+1D122 басовый ключ).
MUSIC_CANDIDATES = [
    "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
    "/usr/share/fonts/gnu-free/FreeSerif.ttf",
    "/usr/share/fonts/truetype/noto/NotoMusic-Regular.ttf",
    "/usr/share/fonts/noto/NotoMusic-Regular.ttf",
    "C:/Windows/Fonts/seguisym.ttf",
    "/System/Library/Fonts/Apple Symbols.ttf",
    "/Library/Fonts/Apple Symbols.ttf",
]
G_CLEF, F_CLEF = 0x1D11E, 0x1D122


class FontSet:
    def __init__(self):
        self.text, self.bold = self._text()
        self.music, self.music_bbox = self._music()

    def _text(self):
        env = os.environ.get("ARRANGER_TEXT_FONT")
        cands = [(env, os.environ.get("ARRANGER_TEXT_FONT_BOLD", env))] if env else []
        cands += [(str(p), str(p)) for p in sorted((HERE / "fonts").glob("*.ttf"))]
        for reg, bold in cands + TEXT_CANDIDATES:
            if reg and os.path.exists(reg):
                pdfmetrics.registerFont(TTFont("ArrText", reg))
                pdfmetrics.registerFont(TTFont("ArrBold", bold if bold and os.path.exists(bold) else reg))
                return "ArrText", "ArrBold"
        raise RuntimeError("Не найден TTF-шрифт с кириллицей. Укажите путь в переменной ARRANGER_TEXT_FONT")

    def _music(self):
        env = os.environ.get("ARRANGER_MUSIC_FONT")
        for path in ([env] if env else []) + MUSIC_CANDIDATES:
            if not path or not os.path.exists(path):
                continue
            try:
                bbox = glyph_bboxes(path, (G_CLEF, F_CLEF))
                if all(bbox.values()):
                    pdfmetrics.registerFont(TTFont("ArrMusic", path))
                    return "ArrMusic", bbox
            except Exception:  # noqa: BLE001 — неподходящий шрифт просто пропускаем
                continue
        return None, {}


def glyph_bboxes(path: str, cps) -> dict[int, tuple[float, float, float, float] | None]:
    """Габариты глифов (в долях em) напрямую из таблицы glyf."""
    f = TTFontFile(path, validate=0)
    upm = f.unitsPerEm
    data = f._ttf_data
    glyf = f.get_table_pos("glyf")[0]
    res = {}
    for cp in cps:
        gid = f.charToGlyph.get(cp)
        if not gid or gid >= len(f.glyphPos) - 1 or f.glyphPos[gid] == f.glyphPos[gid + 1]:
            res[cp] = None
            continue
        off = glyf + f.glyphPos[gid]
        _, x0, y0, x1, y1 = struct.unpack(">hhhhh", data[off:off + 10])
        res[cp] = (x0 / upm, y0 / upm, x1 / upm, y1 / upm)
    return res


@lru_cache(maxsize=1)
def fonts() -> FontSet:
    return FontSet()
