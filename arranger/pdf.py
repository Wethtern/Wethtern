"""Вёрстка нот в PDF средствами reportlab: полная партитура и отдельные партии.

Собственный небольшой «гравёр»: станы, ключи, ключевые знаки, размер, головки, штили,
вязки, флажки, лиги, точки, случайные знаки, паузы, артикуляция, буквенно-цифровые
обозначения аккордов, репетиционные метки, динамика и многотактовые паузы (в партиях).
"""
from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass, field

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as rl_canvas

from . import song as S
from .arrange import ROLE_NAMES, STYLES, Arrangement
from .fonts import F_CLEF, G_CLEF, fonts
from .musicxml import DYN
from .notation import NBar, NItem, NPart, notate, rest_groups

PAGE_W, PAGE_H = A4
MARGIN = 36
DEBUG = False
REF = {"treble": 30, "percussion": 30, "bass": 18}  # диатонический индекс нижней линии (E4 / G2)
SHARP_POS = [8, 5, 9, 6, 3, 7, 4]
FLAT_POS = [4, 7, 3, 6, 2, 5, 1]


def staff_pos(p, clef: str) -> int:
    return p.diatonic - REF[clef]


@dataclass
class Unit:
    """Колонка системы: обычный такт или многотактовая пауза."""
    bar: int              # индекс первого такта
    count: int = 1
    x0: float = 0.0
    x1: float = 0.0
    onset_x: dict[int, float] = field(default_factory=dict)

    @property
    def multirest(self) -> bool:
        return self.count > 1


@dataclass
class Head:
    pos: int
    x: float
    y: float


@dataclass
class Placed:
    it: NItem
    x: float
    heads: list[Head]
    up: bool
    stem_x: float = 0.0
    tip: float = 0.0
    base: float = 0.0


class Engraver:
    def __init__(self, c: rl_canvas.Canvas, sp: float):
        self.c = c
        self.sp = sp
        self.f = fonts()

    # --- текст ---------------------------------------------------------------
    def text(self, x, y, s, size, bold=False, align="left", italic_dyn=False):
        """Текст; символы ♭/♯ рисуются векторно (не все шрифты их содержат)."""
        font = self.f.bold if bold else self.f.text
        if italic_dyn:
            font = "Times-BoldItalic"
        tokens = re.split(r"([♭♯])", s)
        widths = []
        for t in tokens:
            if t in ("♭", "♯"):
                widths.append(size * 0.42)
            else:
                widths.append(self.c.stringWidth(t, font, size))
        total = sum(widths)
        if align == "center":
            x -= total / 2
        elif align == "right":
            x -= total
        self.c.setFont(font, size)
        for t, w in zip(tokens, widths):
            if t == "♭":
                self._flat(x + size * 0.08, y + size * 0.05, size / 3.2)
            elif t == "♯":
                self._sharp(x + size * 0.04, y + size * 0.32, size / 3.6)
            elif t:
                self.c.drawString(x, y, t)
            x += w
        return total

    def chord_symbol(self, x, y, sym, size):
        s = re.sub(r"(?<=[A-G])b", "♭", sym).replace("#", "♯").replace("b9", "♭9").replace("b5", "♭5")
        m = re.match(r"([A-G][♭♯]?)(.*)", s)
        root, rest = m.group(1), m.group(2)
        slash = ""
        if "/" in rest:
            rest, slash = rest.split("/", 1)
            slash = "/" + slash
        w = self.text(x, y, root, size, bold=True)
        rest = rest.replace("maj7", "maj7")
        w += self.text(x + w, y + size * 0.28, rest, size * 0.72, bold=True) if rest else 0
        if slash:
            w += self.text(x + w, y, slash, size * 0.85, bold=True)
        return w

    # --- примитивы ------------------------------------------------------------
    def line(self, x0, y0, x1, y1, w):
        self.c.setLineWidth(w)
        self.c.line(x0, y0, x1, y1)

    def staff(self, x0, x1, yb, lines=5):
        for i in range(lines):
            self.line(x0, yb + i * self.sp, x1, yb + i * self.sp, 0.5)

    def _sharp(self, x, y, sp):
        """♯ с центром по высоте y; x — левый край."""
        c = self.c
        c.setLineWidth(sp * 0.12)
        c.line(x + sp * 0.3, y - sp * 1.25, x + sp * 0.3, y + sp * 1.4)
        c.line(x + sp * 0.75, y - sp * 1.4, x + sp * 0.75, y + sp * 1.25)
        c.setLineWidth(sp * 0.4)
        c.line(x, y - sp * 0.55, x + sp * 1.05, y - sp * 0.25)
        c.line(x, y + sp * 0.25, x + sp * 1.05, y + sp * 0.55)

    def _flat(self, x, y, sp):
        """♭; y — центр «чашки» (на линии/в промежутке звука)."""
        c = self.c
        c.setLineWidth(sp * 0.14)
        c.line(x, y - sp * 0.5, x, y + sp * 2.0)
        p = c.beginPath()
        p.moveTo(x, y - sp * 0.5)
        p.curveTo(x + sp * 1.3, y + sp * 0.2, x + sp * 1.1, y + sp * 0.95, x, y + sp * 0.25)
        p.lineTo(x, y + sp * 0.05)
        p.curveTo(x + sp * 0.75, y + sp * 0.65, x + sp * 0.75, y + sp * 0.05, x, y - sp * 0.3)
        p.close()
        c.drawPath(p, stroke=0, fill=1)

    def _natural(self, x, y, sp):
        c = self.c
        c.setLineWidth(sp * 0.12)
        c.line(x, y - sp * 0.4, x, y + sp * 1.5)
        c.line(x + sp * 0.75, y - sp * 1.5, x + sp * 0.75, y + sp * 0.4)
        c.setLineWidth(sp * 0.38)
        c.line(x, y + sp * 0.3, x + sp * 0.75, y + sp * 0.55)
        c.line(x, y - sp * 0.55, x + sp * 0.75, y - sp * 0.3)

    def accidental(self, kind, x_right, y):
        sp = self.sp
        if kind == "sharp":
            self._sharp(x_right - sp * 1.05, y, sp)
        elif kind == "flat":
            self._flat(x_right - sp * 0.95, y, sp)
        elif kind == "natural":
            self._natural(x_right - sp * 0.75, y, sp)
        elif kind == "flat-flat":
            self._flat(x_right - sp * 0.95, y, sp)
            self._flat(x_right - sp * 1.9, y, sp)
        elif kind == "double-sharp":
            self.c.setFont("Helvetica-Bold", sp * 1.6)
            self.c.drawString(x_right - sp * 1.0, y - sp * 0.5, "x")

    ACC_W = {"sharp": 1.35, "flat": 1.2, "natural": 1.05, "flat-flat": 2.1, "double-sharp": 1.2}

    def clef(self, kind, x, yb):
        sp, c = self.sp, self.c
        if kind == "percussion":
            c.rect(x + sp * 0.4, yb + sp * 1, sp * 0.45, sp * 2, stroke=0, fill=1)
            c.rect(x + sp * 1.25, yb + sp * 1, sp * 0.45, sp * 2, stroke=0, fill=1)
            return
        if self.f.music:
            cp = G_CLEF if kind == "treble" else F_CLEF
            bx0, by0, bx1, by1 = self.f.music_bbox[cp]
            if kind == "treble":
                h, bottom = 7.0 * sp, yb + sp - 2.6 * sp
            else:
                h, bottom = 3.45 * sp, yb + 3 * sp - 2.5 * sp
            size = h / (by1 - by0)
            c.setFont(self.f.music, size)
            c.drawString(x - bx0 * size, bottom - by0 * size, chr(cp))
            return
        # Векторный запасной вариант
        if kind == "treble":
            c.setLineWidth(sp * 0.22)
            p = c.beginPath()
            gx, gy = x + sp * 1.3, yb + sp
            p.moveTo(gx + sp * 0.15, gy - sp * 0.1)
            p.curveTo(gx - sp * 0.9, gy - sp * 0.2, gx - sp * 0.6, gy + sp * 1.6, gx + sp * 0.4, gy + sp * 1.3)
            p.curveTo(gx + sp * 1.5, gy + sp * 0.9, gx + sp * 1.0, gy - sp * 1.2, gx - sp * 0.2, gy - sp * 0.9)
            p.curveTo(gx - sp * 1.6, gy - sp * 0.4, gx - sp * 1.2, gy + sp * 2.4, gx + sp * 0.6, gy + sp * 4.2)
            p.curveTo(gx + sp * 1.0, gy + sp * 4.9, gx + sp * 0.4, gy + sp * 5.4, gx + sp * 0.1, gy + sp * 4.6)
            p.lineTo(gx + sp * 0.5, gy - sp * 2.3)
            c.drawPath(p, stroke=1, fill=0)
            c.circle(gx + sp * 0.1, gy - sp * 2.3, sp * 0.3, stroke=0, fill=1)
        else:
            fy = yb + 3 * sp
            c.circle(x + sp * 0.6, fy, sp * 0.45, stroke=0, fill=1)
            c.setLineWidth(sp * 0.3)
            p = c.beginPath()
            p.moveTo(x + sp * 0.3, fy + sp * 0.2)
            p.curveTo(x + sp * 1.0, fy + sp * 1.3, x + sp * 2.6, fy + sp * 1.0, x + sp * 2.4, fy - sp * 0.4)
            p.curveTo(x + sp * 2.2, fy - sp * 1.6, x + sp * 1.2, fy - sp * 2.2, x + sp * 0.2, fy - sp * 2.6)
            c.drawPath(p, stroke=1, fill=0)
            c.circle(x + sp * 3.0, fy + sp * 0.5, sp * 0.22, stroke=0, fill=1)
            c.circle(x + sp * 3.0, fy - sp * 0.5, sp * 0.22, stroke=0, fill=1)

    def key_signature(self, fifths, clef, x, yb):
        if clef == "percussion" or fifths == 0:
            return 0.0
        sp = self.sp
        shift = -2 if clef == "bass" else 0
        poss = SHARP_POS if fifths > 0 else FLAT_POS
        for i in range(abs(fifths)):
            y = yb + (poss[i] + shift) * sp / 2
            if fifths > 0:
                self._sharp(x + i * sp * 1.05, y, sp)
            else:
                self._flat(x + i * sp * 0.95, y, sp)
        return abs(fifths) * sp * 1.05 + sp * 0.5

    def time_signature(self, x, yb):
        sp = self.sp
        self.c.setFont("Times-Bold", sp * 2.9)
        for y in (yb + sp * 2.15, yb + sp * 0.15):
            self.c.drawCentredString(x + sp * 0.8, y, "4")

    def notehead(self, x, y, kind, filled, whole=False):
        sp, c = self.sp, self.c
        if kind in ("x", "circle-x"):
            c.setLineWidth(sp * 0.16)
            d = sp * 0.48
            c.line(x - d, y - d, x + d, y + d)
            c.line(x - d, y + d, x + d, y - d)
            if kind == "circle-x":
                c.circle(x, y, sp * 0.7, stroke=1, fill=0)
            return
        c.saveState()
        c.translate(x, y)
        if whole:
            c.scale(1.0, 0.62)
            c.ellipse(-sp * 0.82, -sp * 0.78, sp * 0.82, sp * 0.78, stroke=0, fill=1)
            c.setFillGray(1)
            c.rotate(55)
            c.ellipse(-sp * 0.5, -sp * 0.28, sp * 0.5, sp * 0.28, stroke=0, fill=1)
        else:
            c.rotate(20)
            c.ellipse(-sp * 0.62, -sp * 0.42, sp * 0.62, sp * 0.42, stroke=0, fill=1)
            if not filled:
                c.setFillGray(1)
                c.ellipse(-sp * 0.5, -sp * 0.17, sp * 0.5, sp * 0.17, stroke=0, fill=1)
        c.restoreState()

    def parens(self, x, y):
        """Скобки вокруг головки — тихий («призрачный») удар."""
        sp, c = self.sp, self.c
        c.setLineWidth(sp * 0.14)
        for d in (-1, 1):
            p = c.beginPath()
            x0 = x + d * sp * 0.95
            p.moveTo(x0, y + sp * 0.75)
            p.curveTo(x0 + d * sp * 0.4, y + sp * 0.35, x0 + d * sp * 0.4, y - sp * 0.35, x0, y - sp * 0.75)
            c.drawPath(p, stroke=1, fill=0)

    def rest(self, dur, x, yb, full=False):
        sp, c = self.sp, self.c
        mid = yb + 2 * sp
        if full or dur == 16:
            c.rect(x - sp * 0.6, yb + 3 * sp - sp * 0.5, sp * 1.2, sp * 0.5, stroke=0, fill=1)
            return
        if dur == 8:
            c.rect(x - sp * 0.6, mid, sp * 1.2, sp * 0.5, stroke=0, fill=1)
            return
        if dur == 4:
            p = c.beginPath()
            p.moveTo(x - sp * 0.25, mid + sp * 1.5)
            p.lineTo(x + sp * 0.45, mid + sp * 0.65)
            p.lineTo(x - sp * 0.1, mid + sp * 0.05)
            p.lineTo(x + sp * 0.45, mid - sp * 0.75)
            p.curveTo(x - sp * 0.3, mid - sp * 0.6, x - sp * 0.4, mid - sp * 1.1, x - sp * 0.05, mid - sp * 1.5)
            c.setLineWidth(sp * 0.32)
            c.setLineJoin(1)
            c.drawPath(p, stroke=1, fill=0)
            return
        # восьмая / шестнадцатая
        n = 1 if dur in (2, 3) else 2
        c.setLineWidth(sp * 0.16)
        top = mid + sp * 0.5
        c.line(x + sp * 0.55, top + sp * 0.5, x - sp * 0.15 - (n - 1) * sp * 0.3, top - sp * (1.6 + n * 0.5))
        for k in range(n):
            yy = top - k * sp
            cx = x + sp * 0.55 - k * sp * 0.3
            c.circle(cx - sp * 0.75, yy, sp * 0.3, stroke=0, fill=1)
            c.setLineWidth(sp * 0.14)
            c.line(cx - sp * 0.75, yy - sp * 0.1, cx, yy + sp * 0.45)
        if dur == 3:
            c.circle(x + sp * 1.0, mid + sp * 0.5, sp * 0.16, stroke=0, fill=1)

    def flag(self, x, tip, up, n):
        sp, c = self.sp, self.c
        d = -1 if up else 1
        for k in range(n):
            y0 = tip + d * k * sp * 0.85
            p = c.beginPath()
            p.moveTo(x, y0)
            p.curveTo(x + sp * 0.2, y0 + d * sp * 1.0, x + sp * 1.4, y0 + d * sp * 1.3, x + sp * 0.9, y0 + d * sp * 2.9)
            p.curveTo(x + sp * 1.1, y0 + d * sp * 1.7, x + sp * 0.3, y0 + d * sp * 1.4, x, y0 + d * sp * 1.1)
            p.close()
            c.drawPath(p, stroke=0, fill=1)

    def beam(self, x0, y0, x1, y1, up):
        sp, c = self.sp, self.c
        t = sp * 0.48 * (-1 if up else 1)
        p = c.beginPath()
        p.moveTo(x0, y0)
        p.lineTo(x1, y1)
        p.lineTo(x1, y1 + t)
        p.lineTo(x0, y0 + t)
        p.close()
        c.drawPath(p, stroke=0, fill=1)

    def tie(self, x0, x1, y, above):
        sp, c = self.sp, self.c
        d = 1 if above else -1
        h = min(sp * 1.2, sp * 0.4 + (x1 - x0) * 0.08)
        p = c.beginPath()
        p.moveTo(x0, y)
        p.curveTo(x0 + (x1 - x0) * 0.25, y + d * h, x1 - (x1 - x0) * 0.25, y + d * h, x1, y)
        p.curveTo(x1 - (x1 - x0) * 0.25, y + d * (h - sp * 0.22), x0 + (x1 - x0) * 0.25, y + d * (h - sp * 0.22), x0, y)
        c.drawPath(p, stroke=0, fill=1)

    def articulation(self, kind, x, y, above):
        sp, c = self.sp, self.c
        d = 1 if above else -1
        if kind == "staccato":
            c.circle(x, y + d * sp * 0.2, sp * 0.2, stroke=0, fill=1)
        elif kind == "tenuto":
            c.setLineWidth(sp * 0.18)
            c.line(x - sp * 0.6, y + d * sp * 0.2, x + sp * 0.6, y + d * sp * 0.2)
        elif kind == "accent":
            c.setLineWidth(sp * 0.16)
            yy = y + d * sp * 0.5
            c.line(x - sp * 0.75, yy + sp * 0.4, x + sp * 0.75, yy)
            c.line(x + sp * 0.75, yy, x - sp * 0.75, yy - sp * 0.4)
        elif kind == "marcato":
            c.setLineWidth(sp * 0.22)
            yy = y + sp * 0.2
            c.line(x - sp * 0.55, yy, x, yy + sp * 1.2)
            c.line(x, yy + sp * 1.2, x + sp * 0.55, yy)

    def multirest(self, x0, x1, yb, count):
        sp, c = self.sp, self.c
        a, b = x0 + sp * 1.5, x1 - sp * 1.5
        c.rect(a, yb + sp * 1.6, b - a, sp * 0.8, stroke=0, fill=1)
        c.setLineWidth(sp * 0.18)
        c.line(a, yb + sp * 1.0, a, yb + sp * 3.0)
        c.line(b, yb + sp * 1.0, b, yb + sp * 3.0)
        c.setFont("Times-Bold", sp * 2.6)
        c.drawCentredString((x0 + x1) / 2, yb + sp * 4.6, str(count))


# --- раскладка ---------------------------------------------------------------

def gap_width(g: int, sp: float) -> float:
    return sp * (1.7 + 1.25 * math.log2(g))


def unit_natural(unit: Unit, nparts: list[NPart], sp: float) -> tuple[float, list[int]]:
    if unit.multirest:
        return sp * 14, [0]
    onsets = {0}
    for np in nparts:
        bar = np.bars[unit.bar]
        for it in bar.items:
            onsets.add(it.pos)
        for pos, _ in bar.chords:
            onsets.add(pos)
    ons = sorted(onsets)
    w = sp * 1.6
    for i, p in enumerate(ons):
        g = (ons[i + 1] if i + 1 < len(ons) else 16) - p
        w += gap_width(g, sp) + sp * 0.4
    return w + sp * 0.6, ons


def layout_units(units: list[Unit], nparts, sp, x_start, x_end, stretch_limit=1.9):
    nat = []
    for u in units:
        w, ons = unit_natural(u, nparts, sp)
        nat.append((w, ons))
    total = sum(w for w, _ in nat)
    scale = (x_end - x_start) / total if total else 1
    scale = min(scale, stretch_limit)
    x = x_start
    for u, (w, ons) in zip(units, nat):
        u.x0 = x
        u.x1 = x + w * scale
        xx = x + sp * 1.6 * scale
        for i, p in enumerate(ons):
            u.onset_x[p] = xx
            g = (ons[i + 1] if i + 1 < len(ons) else 16) - p
            xx += (gap_width(g, sp) + sp * 0.4) * scale
        x = u.x1
    return x


def extents(np: NPart, units: list[Unit], sp, minimum=2.0) -> tuple[float, float]:
    """(выше верхней линии, ниже нижней линии) в пунктах."""
    hi, lo = 8, 0
    for u in units:
        if u.multirest:
            hi = max(hi, 12)
            continue
        for it in np.bars[u.bar].items:
            for p in it.pitches:
                ps = staff_pos(p, np.clef)
                hi, lo = max(hi, ps), min(lo, ps)
    above = max(sp * minimum, (hi - 8) * sp / 2 + sp * 3.2)
    below = max(sp * minimum, (0 - lo) * sp / 2 + sp * 3.2)
    return above, below


class SystemDrawer:
    def __init__(self, eng: Engraver, arr: Arrangement, nparts: list[NPart], is_score: bool):
        self.e = eng
        self.arr = arr
        self.nparts = nparts
        self.is_score = is_score
        self.sp = eng.sp

    def prefix(self, np: NPart, x, yb, first: bool):
        sp = self.sp
        self.e.clef(np.clef, x + sp * 0.5, yb)
        x += sp * (4.0 if np.clef == "treble" else 4.2 if np.clef == "bass" else 2.6)
        x += self.e.key_signature(np.fifths, np.clef, x, yb)
        if first:
            self.e.time_signature(x, yb)
            x += sp * 2.6
        return x

    def prefix_width(self, first: bool) -> float:
        sp = self.sp
        w = 0.0
        for np in self.nparts:
            ww = sp * (4.0 if np.clef == "treble" else 4.2 if np.clef == "bass" else 2.6)
            ww += abs(np.fifths) * sp * 1.05 + (sp * 0.5 if np.fifths and np.clef != "percussion" else 0)
            if first:
                ww += sp * 2.6
            w = max(w, ww)
        return w + sp * 0.8

    def draw_bar(self, np: NPart, unit: Unit, yb: float, show_chords: bool, ties: list):
        e, sp, c = self.e, self.sp, self.e.c
        bar = np.bars[unit.bar]
        if unit.multirest:
            e.multirest(unit.x0, unit.x1, yb, unit.count)
            if bar.rehearsal:
                self._rehearsal(unit.x0 + sp * 0.2, yb + sp * 7.0, bar.rehearsal)
            return
        if bar.is_rest:
            e.rest(16, (unit.x0 + unit.x1) / 2, yb, full=True)
            self._bar_text(np, bar, unit, yb, show_chords, sp * 5.5)
            return
        placed: list[Placed] = []
        self.max_y = yb + sp * 4
        for it in bar.items:
            x = unit.onset_x[it.pos]
            if it.rest:
                e.rest(it.dur, x + sp * 0.4, yb)
                continue
            heads = []
            poss = sorted(staff_pos(p, np.clef) for p in it.pitches)
            for ps in poss:
                heads.append(Head(ps, x + sp * 0.62, yb + ps * sp / 2))
            placed.append(Placed(it, x + sp * 0.62, heads, True))
        # направление штилей (с учётом вязок)
        groups: list[list[Placed]] = []
        cur: list[Placed] = []
        for pl in placed:
            b = pl.it.beams.get(1)
            if b == "begin":
                cur = [pl]
            elif b in ("continue", "end") and cur:
                cur.append(pl)
                if b == "end":
                    groups.append(cur)
                    cur = []
            else:
                groups.append([pl])
        for g in groups:
            if np.inst.is_drums:
                up = True
            else:
                far_up = max(h.pos for pl in g for h in pl.heads) - 4
                far_dn = 4 - min(h.pos for pl in g for h in pl.heads)
                up = not (far_up > far_dn)
            for pl in g:
                pl.up = up
                hw = sp * 0.6
                # секунды в аккорде — сдвиг головки
                prev = None
                for h in pl.heads:
                    if prev is not None and h.pos - prev.pos == 1 and prev.x == pl.x:
                        h.x = pl.x + (hw * 2 if up else -hw * 2)
                    prev = h
                pl.stem_x = pl.x + (hw - sp * 0.06 if up else -hw + sp * 0.06)
                top = max(h.y for h in pl.heads)
                bot = min(h.y for h in pl.heads)
                pl.base = bot if up else top
                length = sp * 3.5
                pl.tip = top + length if up else bot - length
                mid = yb + 2 * sp
                if up and pl.tip < mid:
                    pl.tip = mid
                if not up and pl.tip > mid:
                    pl.tip = mid
            if len(g) > 1:
                xs = [pl.stem_x for pl in g]
                tips = [pl.tip for pl in g]
                slope = (tips[-1] - tips[0]) / (xs[-1] - xs[0]) if xs[-1] != xs[0] else 0
                slope = max(-0.18, min(0.18, slope))
                has16 = any(pl.it.dur == 1 for pl in g)
                minlen = sp * (3.2 if has16 else 2.9)
                off = 0.0
                for pl in g:
                    ly = tips[0] + slope * (pl.stem_x - xs[0])
                    if up:
                        need = max(h.y for h in pl.heads) + minlen
                        off = max(off, need - ly)
                    else:
                        need = min(h.y for h in pl.heads) - minlen
                        off = min(off, need - ly)
                for pl in g:
                    pl.tip = tips[0] + slope * (pl.stem_x - xs[0]) + off
        # рисуем
        for pl in placed:
            it = pl.it
            filled = it.dur < 8
            whole = it.dur == 16
            for h, head_kind in zip(pl.heads, sorted(range(len(it.heads)), key=lambda k: staff_pos(it.pitches[k], np.clef))):
                kind = it.heads[head_kind]
                self._ledgers(h, yb)
                e.notehead(h.x, h.y, kind, filled, whole)
                if it.parens and it.parens[head_kind]:
                    e.parens(h.x, h.y)
                acc = it.accidentals[head_kind] if it.accidentals else None
                if acc:
                    e.accidental(acc, h.x - sp * 0.85, h.y)
                if it.dots:
                    dy = 0 if h.pos % 2 else sp / 2
                    c.circle(pl.x + sp * 1.35, h.y + dy, sp * 0.19, stroke=0, fill=1)
            if not whole:
                c.setLineWidth(sp * 0.13)
                c.line(pl.stem_x, pl.base, pl.stem_x, pl.tip)
                if it.dur < 4 and 1 not in it.beams:
                    e.flag(pl.stem_x, pl.tip, pl.up, 2 if it.dur == 1 else 1)
            if it.art:
                if it.art == "marcato":
                    y = max(yb + sp * 4.4, max(h.y for h in pl.heads) + sp * 0.8, pl.tip + sp * 0.5 if pl.up else 0)
                    e.articulation("marcato", pl.x, y, True)
                    self.max_y = max(self.max_y, y + sp * 1.5)
                else:
                    above = not pl.up
                    if above:
                        y = max(h.y for h in pl.heads) + sp * 0.6
                    else:
                        y = min(h.y for h in pl.heads) - sp * 0.6
                    e.articulation(it.art, pl.x, y, above)
                    if above:
                        self.max_y = max(self.max_y, y + sp * 1.0)
            ties.append((pl, it))
        for g in groups:
            if len(g) < 2:
                continue
            up = g[0].up
            e.beam(g[0].stem_x, g[0].tip, g[-1].stem_x, g[-1].tip, up)
            slope = (g[-1].tip - g[0].tip) / (g[-1].stem_x - g[0].stem_x) if len(g) > 1 else 0
            d = -sp * 0.78 if up else sp * 0.78
            for k, pl in enumerate(g):
                b2 = pl.it.beams.get(2)
                if not b2:
                    continue
                y = pl.tip + d
                if b2 in ("begin", "continue") and k + 1 < len(g):
                    nx = g[k + 1]
                    e.beam(pl.stem_x, y, nx.stem_x, nx.tip + d, up)
                elif b2 == "forward hook":
                    e.beam(pl.stem_x, y, pl.stem_x + sp * 1.2, y + slope * sp * 1.2, up)
                elif b2 == "backward hook":
                    e.beam(pl.stem_x - sp * 1.2, y - slope * sp * 1.2, pl.stem_x, y, up)
        top_y = max([self.max_y] + [max(h.y for h in pl.heads) for pl in placed]
                    + [pl.tip for pl in placed if pl.up])
        self._bar_text(np, bar, unit, yb, show_chords, top_y - yb + sp * 1.4)

    def _ledgers(self, h: Head, yb):
        sp = self.sp
        if h.pos <= -2:
            for p in range(-2, h.pos - 1, -2):
                self.e.line(h.x - sp * 1.0, yb + p * sp / 2, h.x + sp * 1.0, yb + p * sp / 2, 0.7)
        if h.pos >= 10:
            for p in range(10, h.pos + 1, 2):
                self.e.line(h.x - sp * 1.0, yb + p * sp / 2, h.x + sp * 1.0, yb + p * sp / 2, 0.7)

    def _bar_text(self, np, bar: NBar, unit: Unit, yb, show_chords, top_off):
        sp = self.sp
        y = yb + max(sp * 5.6, top_off)
        if show_chords and bar.chords:
            for pos, sym in bar.chords:
                x = unit.onset_x.get(pos, unit.x0 + sp)
                self.e.chord_symbol(x, y, sym, sp * 2.05)
        if bar.rehearsal and (np is self.nparts[0] or not self.is_score):
            ry = y + (sp * 3.4 if show_chords and bar.chords else sp * 0.4)
            self._rehearsal(unit.x0 + sp * 0.2, ry, bar.rehearsal)

    def _rehearsal(self, x, y, letter):
        sp, c = self.sp, self.e.c
        size = sp * 2.6
        c.setLineWidth(1.0)
        c.rect(x - sp * 0.5, y - sp * 0.6, size * 0.75 + sp, size + sp * 0.4, stroke=1, fill=0)
        c.setFont(self.e.f.bold, size)
        c.drawString(x, y - sp * 0.1, letter)

    def barline(self, x, y_top, y_bot, kind="single"):
        sp = self.sp
        if kind == "final":
            self.e.line(x - sp * 0.9, y_top, x - sp * 0.9, y_bot, 0.7)
            self.e.c.rect(x - sp * 0.5, y_bot, sp * 0.5, y_top - y_bot, stroke=0, fill=1)
        elif kind == "double":
            self.e.line(x - sp * 0.5, y_top, x - sp * 0.5, y_bot, 0.7)
            self.e.line(x, y_top, x, y_bot, 0.7)
        else:
            self.e.line(x, y_top, x, y_bot, 0.7)


# --- страницы ----------------------------------------------------------------

def _header(eng: Engraver, arr: Arrangement, subtitle: str, page: int, right_label: str | None = None):
    c = eng.c
    y = PAGE_H - MARGIN - 14
    if page == 1:
        eng.text(PAGE_W / 2, y - 6, S.TITLE, 22, bold=True, align="center")
        eng.text(PAGE_W / 2, y - 26, subtitle, 11, align="center")
        eng.text(PAGE_W - MARGIN, y - 44, "Аранжировка: прототип аранжировщика", 9, align="right")
        if right_label:
            eng.text(MARGIN, y - 44, right_label, 12, bold=True)
        return y - 64
    eng.text(PAGE_W / 2, y, f"{S.TITLE} — {subtitle.split(' · ')[0]}", 9, align="center")
    return y - 20


def _footer(eng: Engraver, page: int, total_hint: str = ""):
    eng.text(PAGE_W / 2, MARGIN - 14, f"— {page} —", 8, align="center")


def _system_dynamic(eng, np: NPart, unit: Unit, yb, sp):
    bar = np.bars[unit.bar]
    first = next((it for it in bar.items if not it.rest), None)
    if first is None:
        return
    x = unit.onset_x[first.pos]
    eng.text(x, yb - sp * 4.2, DYN[np.part.role][0], sp * 2.4, italic_dyn=True)


def render(arr: Arrangement, part_ids: list[str] | None, is_score: bool) -> bytes:
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=A4)
    style = STYLES[arr.style]
    nparts = [notate(arr, p) for p in arr.parts if part_ids is None or p.id in part_ids]
    if not nparts:
        raise ValueError("Нет партий для печати")
    sp = 3.5 if is_score else 6.2
    eng = Engraver(c, sp)
    if is_score:
        c.setTitle(f"{S.TITLE} — партитура ({style['name']})")
        subtitle = f"{style['name']} · партитура в строе инструментов (transposed score)"
    else:
        np = nparts[0]
        c.setTitle(f"{S.TITLE} — {np.inst.name}")
        role = ROLE_NAMES[np.part.role]
        subtitle = f"{style['name']} · партия: {np.inst.name} · {role}"
    c.setAuthor("Wethtern Arranger prototype")
    c.setSubject(f"Стиль: {style['name']}; состав: " + ", ".join(p.inst.name for p in nparts))

    # колонки
    if is_score:
        all_units = [Unit(b) for b in range(S.BARS)]
        lines = [all_units[i:i + 4] for i in range(0, S.BARS, 4)]
    else:
        all_units = [Unit(b, n) for b, n in rest_groups(nparts[0])]
        lines, cur = [], []
        for u in all_units:
            cap = 5 if any(x.multirest for x in cur) else 4
            if cur and (len(cur) >= cap or nparts[0].bars[u.bar].rehearsal):
                lines.append(cur)
                cur = []
            cur.append(u)
        if cur:
            lines.append(cur)

    drawer = SystemDrawer(eng, arr, nparts, is_score)
    page = 1
    right = None if is_score else nparts[0].inst.name
    y = _header(eng, arr, subtitle, page, right)
    if not is_score and nparts[0].inst.transposing:
        eng.text(MARGIN, y + 6, f"Транспонирующий инструмент {nparts[0].inst.transposition_label}: "
                 "ноты и аккорды записаны в строе инструмента", 8)
    if is_score:
        eng.text(MARGIN, y + 2, "Состав: " + ", ".join(np.inst.name for np in nparts), 8)
        eng.text(MARGIN, y - 9, f"Мелодия: {arr.melody_part.inst.name}", 8, bold=True)
        y -= 14
    name_w_first = 0
    if is_score:
        name_w_first = max(c.stringWidth(np.inst.name, eng.f.text, 8.5) for np in nparts) + 14
        name_w_other = max(c.stringWidth(np.inst.short, eng.f.text, 8) for np in nparts) + 12
    for li, units in enumerate(lines):
        first = li == 0
        left = MARGIN + ((name_w_first if first else name_w_other) if is_score else 0)
        # вертикаль
        ext = [extents(np, units, sp, 1.4 if is_score else 2.0) for np in nparts]
        heights = []
        for k, np in enumerate(nparts):
            above, below = ext[k]
            show_ch = (k == 0) if is_score else True
            has_reh = any(np.bars[u.bar].rehearsal for u in units)
            if show_ch:
                above += sp * 3.0
            if has_reh and (k == 0 or not is_score):
                above += sp * 3.4
            if first and k == 0:
                above += sp * 3.0
            heights.append((above, below))
        need = sum(a + sp * 4 + b for a, b in heights) + (6 if is_score else 4)
        if DEBUG:
            print("system", li, "need", round(need), "y", round(y))
        if y - need < MARGIN + 10:
            _footer(eng, page)
            c.showPage()
            page += 1
            y = _header(eng, arr, subtitle, page)
        ybs = []
        for (above, below) in heights:
            y -= above
            ybs.append(y - sp * 4)
            y = y - sp * 4 - below
        y -= sp * 2.5 if is_score else sp * 1.5
        pre_w = drawer.prefix_width(first)
        x_start = left + pre_w
        stretch = 1.9 if (is_score or li < len(lines) - 1 or len(units) >= 3) else 1.6
        x_end = layout_units(units, nparts, sp, x_start, PAGE_W - MARGIN, stretch)
        top, bottom = ybs[0] + sp * 4, ybs[-1]
        # имена инструментов
        for np, yb in zip(nparts, ybs):
            if is_score:
                nm = np.inst.name if first else np.inst.short
                eng.text(left - 8, yb + sp * 1.3, nm, 8.5 if first else 8, align="right")
            eng.staff(left, x_end, yb)
            drawer.prefix(np, left, yb, first)
        # левая системная черта и скобка духовых
        eng.line(left, top, left, bottom, 0.8)
        if is_score and len(nparts) > 1:
            winds = [yb for np, yb in zip(nparts, ybs) if not np.inst.is_drums]
            if winds:
                bx = left - 4
                c.rect(bx - 2, winds[-1], 2.4, winds[0] + sp * 4 - winds[-1], stroke=0, fill=1)
        # номер такта
        if units[0].bar > 0:
            eng.text(left, top + sp * 1.2 + (sp * 2.5 if not is_score else sp * 2.0), str(units[0].bar + 1), sp * 1.5)
        if first:
            label = f"{style['label']}  ♩ = {arr.tempo}"
            tx = x_start
            ty = top + heights[0][0] - sp * 2.4
            c.setFont(eng.f.bold, sp * 2.1)
            c.drawString(tx, ty, f"{style['label']}  ")
            w = c.stringWidth(f"{style['label']}  ", eng.f.bold, sp * 2.1)
            # четвертная нота в обозначении темпа
            eng.notehead(tx + w + sp * 0.6, ty + sp * 0.4, "normal", True)
            eng.line(tx + w + sp * 1.15, ty + sp * 0.4, tx + w + sp * 1.15, ty + sp * 3.2, sp * 0.13)
            c.setFont(eng.f.bold, sp * 2.1)
            c.drawString(tx + w + sp * 1.9, ty, f"= {arr.tempo}")
            del label
        ties = {np.part.id: [] for np in nparts}
        for k, (np, yb) in enumerate(zip(nparts, ybs)):
            show_ch = (k == 0) if is_score else True
            for u in units:
                drawer.draw_bar(np, u, yb, show_ch, ties[np.part.id])
                if np.part.role and u.bar == next((b.number - 1 for b in np.bars if not b.is_rest), -1) \
                        and not u.multirest:
                    _system_dynamic(eng, np, u, yb, sp)
            if np.part.role == "melody" and first and arr.melody_part.inst.id != "tpt":
                eng.text(x_start + sp * 3, yb - sp * 4.0, "мелодия (вместо трубы)", max(6.5, sp * 1.5))
        # тактовые черты
        groups = []
        if is_score:
            wi = [i for i, np in enumerate(nparts) if not np.inst.is_drums]
            di = [i for i, np in enumerate(nparts) if np.inst.is_drums]
            if wi:
                groups.append((ybs[wi[0]] + sp * 4, ybs[wi[-1]]))
            if di:
                groups.append((ybs[di[0]] + sp * 4, ybs[di[0]]))
        else:
            groups.append((ybs[0] + sp * 4, ybs[0]))
        for u in units:
            last_bar = u.bar + u.count - 1
            kind = "final" if last_bar == S.BARS - 1 else "double" if (last_bar + 2) in S.REHEARSAL else "single"
            for gt, gb in groups:
                drawer.barline(u.x1, gt, gb, kind)
        # лиги
        for np, yb in zip(nparts, ybs):
            lst = ties[np.part.id]
            for i, (pl, it) in enumerate(lst):
                if not it.tie_start:
                    continue
                above = not pl.up
                h = pl.heads[0]
                y0 = h.y + (sp * 0.7 if above else -sp * 0.7)
                if i + 1 < len(lst):
                    nx = lst[i + 1][0]
                    x1 = nx.heads[0].x - sp * 0.6
                else:
                    x1 = x_end - sp * 0.3
                eng.tie(h.x + sp * 0.6, x1, y0, above)
    _footer(eng, page)
    c.showPage()
    c.save()
    return buf.getvalue()


def score_pdf(arr: Arrangement) -> bytes:
    return render(arr, None, True)


def part_pdf(arr: Arrangement, pid: str) -> bytes:
    return render(arr, [pid], False)
