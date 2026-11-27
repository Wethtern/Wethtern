"""Движок аранжировки: распределение ролей, бас, ударные, фоны духовых для свинга и фанка."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import song as S
from .instruments import BY_ID, ORDER, Instrument
from .theory import Chord, Pitch, parse_bar_chords, pitch_at_or_below, pitch_with_step_near

STYLES = {
    "swing": {"name": "Свинг", "tempo": 160, "label": "Medium Swing", "swing": True},
    "funk": {"name": "Фанк", "tempo": 100, "label": "Funk", "swing": False},
}

VEL_MELODY, VEL_HARMONY, VEL_BASS = 118, 58, 88


@dataclass
class Event:
    start: int                      # в шестнадцатых от начала
    dur: int
    pitches: tuple[Pitch, ...] = ()  # концертный строй
    art: str | None = None           # staccato | accent | tenuto | marcato
    vel: int = 80
    drums: tuple[str, ...] = ()


@dataclass
class Part:
    inst: Instrument
    role: str                        # melody | harmony | bass | drums
    events: list[Event] = field(default_factory=list)
    octave_shift: int = 0            # для мелодии: сдвиг относительно оригинала

    @property
    def id(self) -> str:
        return self.inst.id


@dataclass
class Arrangement:
    style: str
    tempo: int
    chord_text: list[str]
    chords: list[list[Chord]]
    parts: list[Part]
    warnings: list[str]

    def part(self, pid: str) -> Part:
        return next(p for p in self.parts if p.id == pid)

    @property
    def melody_part(self) -> Part:
        return next(p for p in self.parts if p.role == "melody")

    def chord_at(self, pos: int) -> Chord:
        segs = self.chords[pos // S.BAR_LEN]
        return segs[0] if len(segs) == 1 else segs[(pos % S.BAR_LEN) // 8]


class ArrangeError(ValueError):
    pass


ROLE_NAMES = {"melody": "мелодия", "harmony": "гармония (фоны)", "bass": "басовая линия", "drums": "ритм"}


def parse_chords(chord_text: list[str]) -> list[list[Chord]]:
    if len(chord_text) != S.BARS:
        raise ArrangeError(f"Нужно {S.BARS} тактов гармонии, получено {len(chord_text)}")
    out, errors = [], []
    for i, t in enumerate(chord_text):
        try:
            out.append(parse_bar_chords(t))
        except ValueError as e:
            errors.append(f"Такт {i + 1}: {e}")
    if errors:
        raise ArrangeError("; ".join(errors))
    return out


def assign_roles(lineup: list[str]) -> dict[str, str]:
    ids = [i for i in ORDER if i in set(lineup)]
    unknown = set(lineup) - set(ORDER)
    if unknown:
        raise ArrangeError(f"Неизвестные инструменты: {', '.join(sorted(unknown))}")
    winds = [i for i in ids if not BY_ID[i].is_drums]
    if not winds:
        raise ArrangeError("Выберите хотя бы один духовой инструмент — иначе мелодию некому играть")
    roles: dict[str, str] = {}
    melody = min(winds, key=lambda i: BY_ID[i].melody_priority)
    roles[melody] = "melody"
    rest = [i for i in winds if i != melody]
    for cand in ("tba", "tb2", "tb1"):
        if cand in rest:
            roles[cand] = "bass"
            rest.remove(cand)
            break
    for i in rest:
        roles[i] = "harmony"
    if "drs" in ids:
        roles["drs"] = "drums"
    return {i: roles[i] for i in ids}


def melody_shift(inst: Instrument, notes) -> int:
    lo = min(n.pitch.midi for n in notes if n.pitch)
    hi = max(n.pitch.midi for n in notes if n.pitch)
    t = inst.written_from_concert[1]
    wlo, whi = inst.melody_written_range
    for shift in (0, -12, -24, 12):
        if wlo <= lo + shift + t and hi + shift + t <= whi:
            return shift
    return -12


# --- мелодия ---------------------------------------------------------------

def build_melody(part: Part, style: str) -> None:
    notes = S.melody()
    part.octave_shift = melody_shift(part.inst, notes)
    oct_ = part.octave_shift // 12
    for n in notes:
        if n.pitch is None:
            continue
        p = Pitch(n.pitch.step, n.pitch.alter, n.pitch.octave + oct_)
        part.events.append(Event(n.start, n.dur, (p,), None, VEL_MELODY))


# --- фоны духовых ------------------------------------------------------------

def harmony_rhythm(style: str, bar: int, nchords: int) -> list[tuple[int, int, str, int]]:
    """(позиция в такте, длительность, артикуляция, индекс аккорда в такте)."""
    if bar < 4:
        return []  # первые 4 такта — тема с ритм-группой, духовые молчат (многотактовая пауза)
    two = nchords == 2
    if style == "swing":
        if bar == 15:
            return [(0, 8, "tenuto", 0), (8, 8, "accent", 1)] if two else [(0, 16, "accent", 0)]
        if bar < 8:  # A: длинные «подушки»
            if bar == 7:
                return [(0, 8, "tenuto", 0)] if not two else [(0, 8, "tenuto", 0), (8, 6, "tenuto", 1)]
            return [(0, 8, "tenuto", 0), (8, 8, "tenuto", 1)] if two else [(0, 16, "tenuto", 0)]
        if two:  # B: ритмические «кики»
            return [(0, 4, "accent", 0), (8, 6, "tenuto", 1)]
        if bar % 2 == 0:
            return [(0, 4, "marcato", 0), (6, 2, "accent", 0)]
        return [(2, 2, "accent", 0), (8, 8, "tenuto", 0)]
    # funk: короткие синкопированные «стэбы» на сетке шестнадцатых
    if bar == 15:
        return [(0, 4, "marcato", 0), (8, 4, "marcato", 1)] if two else [(0, 4, "marcato", 0)]
    if two:
        return [(0, 2, "staccato", 0), (3, 1, "accent", 0), (8, 2, "staccato", 1),
                (11, 1, "accent", 1), (14, 2, "staccato", 1)]
    if bar % 2 == 0:
        return [(0, 2, "staccato", 0), (3, 1, "accent", 0), (6, 2, "staccato", 0), (10, 2, "accent", 0)]
    return [(2, 2, "staccato", 0), (7, 1, "accent", 0), (8, 4, "tenuto", 0), (14, 2, "staccato", 0)]


def melody_cap(mel: Part, start: int, end: int) -> int:
    """Нижняя граница мелодии на отрезке: фоны держим ниже неё."""
    over = [e.pitches[0].midi for e in mel.events if e.start < end and e.start + e.dur > start]
    if not over:
        prev = [e for e in mel.events if e.start < start]
        nxt = [e for e in mel.events if e.start >= end]
        cand = ([prev[-1].pitches[0].midi] if prev else []) + ([nxt[0].pitches[0].midi] if nxt else [])
        over = cand or [72]
    return min(over)


def voice_chord(chord: Chord, players: list[Instrument], cap: int) -> list[Pitch | None]:
    """Плотное расположение сверху вниз под мелодией; при нехватке места — пауза у голоса."""
    pri = chord.voicing_priority()
    if len(players) <= 2:
        pri = [t for t in pri if t in (chord.third(), chord.seventh())] + pri
        pri = list(dict.fromkeys(pri))
    remaining = pri[: max(1, len(players))]
    limit = cap
    res: list[Pitch | None] = []
    for pl in players:
        lo, hi = pl.concert_range
        lim = min(limit, hi)
        best = None
        for t in remaining:
            p = pitch_at_or_below(t[0], t[1], lim)
            if best is None or p.midi > best[0].midi:
                best = (p, t)
        if best is None or best[0].midi < lo:
            res.append(None)
            continue
        p, t = best
        res.append(p)
        remaining = [x for x in remaining if x != t] or pri[:]
        limit = p.midi - 1
    return res


def build_harmony(arr: Arrangement, players: list[Part], mel: Part) -> None:
    if not players:
        return
    players = sorted(players, key=lambda p: ORDER.index(p.id))  # сверху вниз в порядке партитуры
    top_limit = 75  # фоны не выше E♭5 (концертно)
    for bar in range(S.BARS):
        segs = arr.chords[bar]
        for pos, dur, art, ci in harmony_rhythm(arr.style, bar, len(segs)):
            start = bar * S.BAR_LEN + pos
            chord = segs[min(ci, len(segs) - 1)]
            cap = min(melody_cap(mel, start, start + dur) - 1, top_limit)
            voicing = voice_chord(chord, [p.inst for p in players], cap)
            for part, pitch in zip(players, voicing):
                if pitch is not None:
                    part.events.append(Event(start, dur, (pitch,), art, VEL_HARMONY))


# --- бас ----------------------------------------------------------------------

def bass_range(inst: Instrument) -> tuple[int, int]:
    return (31, 53) if inst.id == "tba" else (40, 62)


def fit(p: Pitch, lo: int, hi: int) -> Pitch:
    while p.midi < lo:
        p = Pitch(p.step, p.alter, p.octave + 1)
    while p.midi > hi:
        p = Pitch(p.step, p.alter, p.octave - 1)
    return p


def approach(target: Pitch, from_below: bool) -> Pitch:
    if from_below:
        return target.transpose(-1, -1)
    p = target.transpose(1, 1)
    if p.alter == -1 and p.step in (0, 3):  # C♭/F♭ -> B/E
        p = target.transpose(0, 1)
    return p


def build_bass(arr: Arrangement, part: Part) -> None:
    lo, hi = bass_range(part.inst)
    mid = (lo + hi) // 2 - 3
    if arr.style == "swing":
        beats = S.BARS * 4
        prev = mid
        for b in range(beats):
            pos = b * 4
            bar = b // 4
            chord = arr.chord_at(pos)
            if bar == S.BARS - 1:
                two = len(arr.chords[bar]) == 2
                if b % 4 == 0 or (two and b % 4 == 2):
                    p = fit(pitch_with_step_near(chord.bass_step, chord.bass_alter, prev), lo, hi)
                    part.events.append(Event(pos, 8 if two else 16, (p,), "accent", VEL_BASS))
                    prev = p.midi
                continue
            starts_chord = pos == 0 or arr.chord_at(pos - 4) is not chord or (pos % 8 == 0 and len(arr.chords[bar]) == 2)
            next_new = (b + 1 < beats) and (arr.chord_at(pos + 4) is not chord)
            if starts_chord:
                p = pitch_with_step_near(chord.bass_step, chord.bass_alter, prev)
            elif next_new:
                nxt = arr.chord_at(pos + 4)
                target = fit(pitch_with_step_near(nxt.bass_step, nxt.bass_alter, prev), lo, hi)
                p = approach(target, from_below=prev < target.midi)
            else:
                k = (pos % 8) // 4 if len(arr.chords[bar]) == 2 else (pos % 16) // 4
                variant = bar % 2
                tones = [chord.third(), chord.fifth(), chord.seventh()] if variant == 0 else \
                    [chord.fifth(), chord.seventh(), chord.third()]
                t = tones[(k - 1) % 3]
                p = pitch_with_step_near(t[0], t[1], prev + (2 if variant == 0 else -2))
            p = fit(p, lo, hi)
            part.events.append(Event(pos, 4, (p,), None, VEL_BASS))
            prev = p.midi
        return
    # funk
    single = [(0, 3, "R", "accent"), (3, 1, "R8", "staccato"), (6, 2, "7", "staccato"),
              (10, 2, "R", None), (13, 1, "5", "staccato"), (14, 2, "R8", "staccato")]
    double = [(0, 3, "R", "accent", 0), (3, 1, "R8", "staccato", 0), (6, 2, "5", "staccato", 0),
              (8, 3, "R", "accent", 1), (11, 1, "R8", "staccato", 1), (14, 2, "5", "staccato", 1)]
    base_mid = lo + 6
    for bar in range(S.BARS):
        segs = arr.chords[bar]
        if bar == S.BARS - 1:
            pat = [(0, 4, "R", "marcato", 0)] + ([(8, 4, "R", "marcato", 1)] if len(segs) == 2 else [])
        elif len(segs) == 2:
            pat = double
        else:
            pat = [x + (0,) for x in single]
        for pos, dur, role, art, ci in pat:
            chord = segs[min(ci, len(segs) - 1)]
            root = fit(pitch_with_step_near(chord.bass_step, chord.bass_alter, base_mid), lo, hi - 12)
            if role == "R":
                p = root
            elif role == "R8":
                p = Pitch(root.step, root.alter, root.octave + 1)
            else:
                t = chord.seventh() if role == "7" else chord.fifth()
                p = pitch_with_step_near(t[0], t[1], root.midi + (9 if role == "7" else 7))
                if p.midi < root.midi:
                    p = Pitch(p.step, p.alter, p.octave + 1)
            part.events.append(Event(bar * S.BAR_LEN + pos, dur, (fit(p, lo, hi),), art, VEL_BASS))


# --- ударные ------------------------------------------------------------------

DRUM_VEL = {"kick": 84, "snare": 92, "ghost": 38, "hh": 62, "hhopen": 70, "hhpedal": 55,
            "ride": 72, "crash": 90, "tom": 85, "floortom": 85}


def drum_hits(style: str, bar: int, two_chords: bool = False) -> dict[int, list[str]]:
    hits: dict[int, list[str]] = {}

    def add(pos, *ks):
        hits.setdefault(pos, []).extend(ks)

    last = S.BARS - 1
    if bar == last:
        add(0, "crash", "kick")
        if two_chords:  # второй аккорд финального такта — тоже с ударом
            add(8, "crash", "kick")
        return hits
    if style == "swing":
        fill = bar in (7,)
        for p in (0, 4, 6, 8, 12, 14):
            if not (fill and p >= 8):
                add(p, "ride")
        add(4, "hhpedal")
        add(12, "hhpedal")
        if bar in (0, 8):
            add(0, "crash", "kick")
        if bar % 2 == 1 and not fill:
            add(14, "ghost")
        if bar % 4 == 2:
            add(10, "ghost")
        if fill:
            add(8, "snare")
            add(10, "snare")
            add(12, "tom")
            add(14, "floortom", "kick")
        if bar == 14:
            add(14, "snare", "kick")
    else:
        fill = bar == 7
        for p in range(0, 16, 2):
            if not (fill and p >= 12):
                add(p, "hh")
        add(4, "snare")
        if not fill:
            add(12, "snare")
            add(7, "ghost")
            add(15, "ghost")
        kicks = (0, 6, 10) if bar % 2 == 0 else (0, 3, 8, 10)
        for k in kicks:
            add(k, "kick")
        if bar in (0, 4, 8, 12):
            hits[0] = ["crash" if k == "hh" else k for k in hits[0]]
        if fill:
            for p in (12, 13, 14, 15):
                add(p, "snare" if p % 2 == 0 else "tom")
    return {p: list(dict.fromkeys(v)) for p, v in sorted(hits.items())}


def build_drums(arr: Arrangement, part: Part) -> None:
    for bar in range(S.BARS):
        hits = drum_hits(arr.style, bar, len(arr.chords[bar]) == 2)
        poss = sorted(hits)
        for i, pos in enumerate(poss):
            nxt = poss[i + 1] if i + 1 < len(poss) else S.BAR_LEN
            dur = nxt - pos
            if bar == S.BARS - 1 and arr.style == "funk":
                dur = 4
            vel = max(DRUM_VEL[k] for k in hits[pos])
            art = "accent" if "snare" in hits[pos] and arr.style == "funk" else None
            part.events.append(Event(bar * S.BAR_LEN + pos, dur, (), art, vel, tuple(hits[pos])))


# --- сборка -----------------------------------------------------------------------

def arrange(chord_text: list[str] | None = None, style: str = "swing", lineup: list[str] | None = None) -> Arrangement:
    if style not in STYLES:
        raise ArrangeError(f"Неизвестный стиль: {style}")
    chord_text = list(chord_text or S.DEFAULT_CHORDS)
    chords = parse_chords(chord_text)
    roles = assign_roles(lineup if lineup is not None else ORDER)
    parts = [Part(BY_ID[i], r) for i, r in roles.items()]
    arr = Arrangement(style, STYLES[style]["tempo"], [" ".join(c.symbol for c in b) for b in chords], chords, parts, [])
    mel = arr.melody_part
    build_melody(mel, style)
    build_harmony(arr, [p for p in parts if p.role == "harmony"], mel)
    for p in parts:
        if p.role == "bass":
            build_bass(arr, p)
        elif p.role == "drums":
            build_drums(arr, p)
    if mel.inst.id != "tpt":
        arr.warnings.append(f"Трубы нет в составе — мелодию играет {mel.inst.name}"
                            + (f" (на октаву ниже оригинала)" if mel.octave_shift == -12 else
                               f" (на две октавы ниже)" if mel.octave_shift == -24 else ""))
    if not any(p.role == "bass" for p in parts):
        arr.warnings.append("Нет инструмента для басовой линии (туба/тромбоны не выбраны)")
    if not any(p.role == "drums" for p in parts):
        arr.warnings.append("Ударная установка не выбрана — нет ритм-секции")
    for p in parts:
        p.events.sort(key=lambda e: e.start)
    return arr
