"""Экспорт в MusicXML 3.1 (partwise) — открывается в Sibelius, MuseScore, Dorico, Finale.

Ноты пишутся в записанном (транспонированном) строе с элементом <transpose>, поэтому
Sibelius сам переключает партитуру concert/transposed и создаёт корректные партии.
"""
from __future__ import annotations

import datetime as _dt
import xml.etree.ElementTree as ET

from . import song as S
from .arrange import STYLES, Arrangement
from .instruments import DRUMS
from .notation import NItem, NPart, notate, rest_groups
from .theory import STEPS, parse_chord

SOUNDS = {"tpt": "brass.trumpet", "asx": "wind.reed.saxophone.alto", "tsx": "wind.reed.saxophone.tenor",
          "tb1": "brass.trombone", "tb2": "brass.trombone", "tba": "brass.tuba", "drs": "drum.group.set"}
EN_NAMES = {"tpt": "Trumpet in Bb", "asx": "Alto Saxophone", "tsx": "Tenor Saxophone",
            "tb1": "Trombone", "tb2": "Trombone", "tba": "Tuba", "drs": "Drum Set"}
DYN = {"melody": ("f", 88), "harmony": ("mp", 54), "bass": ("mf", 71), "drums": ("mf", 71)}
ART = {"staccato": "staccato", "accent": "accent", "tenuto": "tenuto", "marcato": "strong-accent"}


def _sub(parent, tag, _text=None, **attrs):
    el = ET.SubElement(parent, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items() if v is not None})
    if _text is not None:
        el.text = str(_text)
    return el


def _harmony(parent, symbol: str, offset: int):
    c = parse_chord(symbol)
    h = _sub(parent, "harmony", print_frame="no")
    r = _sub(h, "root")
    _sub(r, "root-step", STEPS[c.root_step])
    if c.root_alter:
        _sub(r, "root-alter", c.root_alter)
    _sub(h, "kind", c.kind, text=c.symbol_suffix if c.symbol_suffix else "")
    if (c.bass_step, c.bass_alter) != (c.root_step, c.root_alter):
        b = _sub(h, "bass")
        _sub(b, "bass-step", STEPS[c.bass_step])
        if c.bass_alter:
            _sub(b, "bass-alter", c.bass_alter)
    degrees = {"7sus4": [("7", 0, "add"), ("4", 0, "add"), ("3", 0, "subtract")],
               "7b9": [("9", -1, "add")], "13": []}.get(c.quality, [])
    for val, alt, typ in degrees:
        d = _sub(h, "degree")
        _sub(d, "degree-value", val)
        _sub(d, "degree-alter", alt)
        _sub(d, "degree-type", typ)
    if offset:
        _sub(h, "offset", offset)


def _direction(measure, placement="above", words=None, bold=False, rehearsal=None, tempo=None,
               dynamic=None, dyn_value=None):
    d = _sub(measure, "direction", placement=placement)
    if rehearsal:
        dt = _sub(d, "direction-type")
        _sub(dt, "rehearsal", rehearsal, enclosure="square", font_weight="bold")
    if words:
        dt = _sub(d, "direction-type")
        kw = {"font_weight": "bold"} if bold else {"font_style": "italic"}
        _sub(dt, "words", words, **kw)
    if tempo:
        dt = _sub(d, "direction-type")
        m = _sub(dt, "metronome", parentheses="no")
        _sub(m, "beat-unit", "quarter")
        _sub(m, "per-minute", tempo)
    if dynamic:
        dt = _sub(d, "direction-type")
        dy = _sub(dt, "dynamics")
        _sub(dy, dynamic)
    if tempo or dyn_value:
        kw = {}
        if tempo:
            kw["tempo"] = tempo
        if dyn_value:
            kw["dynamics"] = dyn_value
        _sub(d, "sound", **kw)


def _note(measure, it: NItem, pid: str, drums: bool):
    if it.rest:
        n = _sub(measure, "note")
        if it.full_bar_rest:
            _sub(n, "rest", measure="yes")
            _sub(n, "duration", 16)
            _sub(n, "voice", 1)
        else:
            _sub(n, "rest")
            _sub(n, "duration", it.dur)
            _sub(n, "voice", 1)
            _sub(n, "type", it.type)
            for _ in range(it.dots):
                _sub(n, "dot")
        return
    for k, p in enumerate(it.pitches):
        n = _sub(measure, "note")
        if k:
            _sub(n, "chord")
        if drums:
            u = _sub(n, "unpitched")
            _sub(u, "display-step", STEPS[p.step])
            _sub(u, "display-octave", p.octave)
        else:
            pe = _sub(n, "pitch")
            _sub(pe, "step", STEPS[p.step])
            if p.alter:
                _sub(pe, "alter", p.alter)
            _sub(pe, "octave", p.octave)
        _sub(n, "duration", it.dur)
        if it.tie_stop:
            _sub(n, "tie", type="stop")
        if it.tie_start:
            _sub(n, "tie", type="start")
        if drums:
            _sub(n, "instrument", id=f"{pid}-I{DRUMS[it.drums[k]][2]}")
        _sub(n, "voice", 1)
        _sub(n, "type", it.type)
        for _ in range(it.dots):
            _sub(n, "dot")
        if it.accidentals and it.accidentals[k]:
            _sub(n, "accidental", it.accidentals[k])
        if drums:
            _sub(n, "stem", "up")
            paren = bool(it.parens and it.parens[k])
            if it.heads[k] != "normal" or paren:
                _sub(n, "notehead", it.heads[k], parentheses="yes" if paren else None)
        if k == 0:
            for lvl in sorted(it.beams):
                _sub(n, "beam", it.beams[lvl], number=lvl)
        nots = []
        if it.tie_stop:
            nots.append(("tied", "stop"))
        if it.tie_start:
            nots.append(("tied", "start"))
        if nots or (it.art and k == 0):
            ns = _sub(n, "notations")
            for tag, typ in nots:
                _sub(ns, tag, type=typ)
            if it.art and k == 0:
                a = _sub(ns, "articulations")
                _sub(a, ART[it.art])


def _part_list(root, nparts: list[NPart]):
    pl = _sub(root, "part-list")
    for idx, np in enumerate(nparts):
        pid = f"P{idx + 1}"
        inst = np.inst
        sp = _sub(pl, "score-part", id=pid)
        _sub(sp, "part-name", inst.name)
        _sub(sp, "part-abbreviation", inst.short)
        if inst.is_drums:
            for dk, (_, _, gm, nm) in sorted(DRUMS.items(), key=lambda x: x[1][2]):
                if dk == "ghost":
                    continue
                si = _sub(sp, "score-instrument", id=f"{pid}-I{gm}")
                _sub(si, "instrument-name", nm)
            for dk, (_, _, gm, nm) in sorted(DRUMS.items(), key=lambda x: x[1][2]):
                if dk == "ghost":
                    continue
                mi = _sub(sp, "midi-instrument", id=f"{pid}-I{gm}")
                _sub(mi, "midi-channel", 10)
                _sub(mi, "midi-unpitched", gm + 1)
        else:
            si = _sub(sp, "score-instrument", id=f"{pid}-I1")
            _sub(si, "instrument-name", EN_NAMES[inst.id])
            _sub(si, "instrument-sound", SOUNDS[inst.id])
            mi = _sub(sp, "midi-instrument", id=f"{pid}-I1")
            _sub(mi, "midi-channel", idx + 1 if idx + 1 < 10 else idx + 2)
            _sub(mi, "midi-program", inst.midi_program)


def build(arr: Arrangement, part_ids: list[str] | None = None, multirests: bool = False) -> bytes:
    nparts = [notate(arr, p) for p in arr.parts if part_ids is None or p.id in part_ids]
    style = STYLES[arr.style]
    root = ET.Element("score-partwise", version="3.1")
    work = _sub(root, "work")
    title = S.TITLE + (f" — {nparts[0].inst.name}" if part_ids and len(nparts) == 1 else "")
    _sub(work, "work-title", title)
    ident = _sub(root, "identification")
    _sub(ident, "creator", "Прототип аранжировщика", type="arranger")
    enc = _sub(ident, "encoding")
    _sub(enc, "software", "Wethtern Arranger prototype")
    _sub(enc, "encoding-date", _dt.date.today().isoformat())
    _sub(enc, "supports", element="accidental", type="yes")
    _sub(enc, "supports", element="beam", type="yes")
    _sub(enc, "supports", element="stem", type="yes")
    cr = _sub(root, "credit", page=1)
    _sub(cr, "credit-words", S.TITLE, default_x=595, default_y=1600, justify="center", valign="top",
         font_size=22, font_weight="bold")
    cr2 = _sub(root, "credit", page=1)
    _sub(cr2, "credit-words", f"{style['name']} · {S.SUBTITLE}", default_x=595, default_y=1550,
         justify="center", valign="top", font_size=12)
    _part_list(root, nparts)
    mel_id = arr.melody_part.id
    for idx, np in enumerate(nparts):
        pid = f"P{idx + 1}"
        pe = _sub(root, "part", id=pid)
        groups = {start: cnt for start, cnt in rest_groups(np)} if multirests else {}
        first_sound = next((b.number for b in np.bars if not b.is_rest), None)
        for bar in np.bars:
            m = _sub(pe, "measure", number=bar.number)
            attrs = None
            if bar.number == 1:
                attrs = _sub(m, "attributes")
                _sub(attrs, "divisions", 4)
                k = _sub(attrs, "key")
                _sub(k, "fifths", np.fifths)
                _sub(k, "mode", "major")
                t = _sub(attrs, "time")
                _sub(t, "beats", 4)
                _sub(t, "beat-type", 4)
                c = _sub(attrs, "clef")
                if np.clef == "treble":
                    _sub(c, "sign", "G"), _sub(c, "line", 2)
                elif np.clef == "bass":
                    _sub(c, "sign", "F"), _sub(c, "line", 4)
                else:
                    _sub(c, "sign", "percussion"), _sub(c, "line", 2)
                if np.inst.transposing:
                    tr = _sub(attrs, "transpose")
                    dia, chrom = np.transpose
                    octv = 0
                    while chrom <= -12:
                        chrom += 12
                        dia += 7
                        octv -= 1
                    _sub(tr, "diatonic", dia)
                    _sub(tr, "chromatic", chrom)
                    if octv:
                        _sub(tr, "octave-change", octv)
            if multirests and groups.get(bar.number - 1, 1) > 1:
                if attrs is None:
                    attrs = _sub(m, "attributes")
                ms = _sub(attrs, "measure-style")
                _sub(ms, "multiple-rest", groups[bar.number - 1])
            if bar.number == 1:
                _direction(m, words=style["label"], bold=True, tempo=arr.tempo)
            if bar.rehearsal:
                _direction(m, rehearsal=bar.rehearsal)
            if bar.number == 1 and np.part.id == mel_id and mel_id != "tpt":
                _direction(m, words="Мелодия (вместо трубы)")
            if bar.number == first_sound:
                dname, dval = DYN[np.part.role]
                _direction(m, placement="below", dynamic=dname, dyn_value=dval)
            chord_iter = list(bar.chords)
            for it in bar.items:
                while chord_iter and chord_iter[0][0] < it.pos + it.dur:
                    cpos, sym = chord_iter.pop(0)
                    _harmony(m, sym, cpos - it.pos)
                _note(m, it, pid, np.inst.is_drums)
            if bar.number == S.BARS:
                bl = _sub(m, "barline", location="right")
                _sub(bl, "bar-style", "light-heavy")
            elif (bar.number + 1) in S.REHEARSAL:
                bl = _sub(m, "barline", location="right")
                _sub(bl, "bar-style", "light-light")
    ET.indent(root, space="  ")
    body = ET.tostring(root, encoding="unicode")
    head = ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
            '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 Partwise//EN" '
            '"http://www.musicxml.org/dtds/partwise.dtd">\n')
    return (head + body + "\n").encode("utf-8")


def score_xml(arr: Arrangement) -> bytes:
    return build(arr)


def part_xml(arr: Arrangement, pid: str) -> bytes:
    return build(arr, [pid], multirests=True)
