"""Перевод событий аранжировки в нотную запись: транспозиция, деление длительностей,
лиги, группировка, случайные знаки, многотактовые паузы. Общая основа для MusicXML и PDF."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import song as S
from .arrange import Arrangement, Part
from .instruments import DRUMS, Instrument
from .theory import Pitch, key_alterations, major_key_fifths, parse_pitch, simplify

TYPES = {16: ("whole", 0), 12: ("half", 1), 8: ("half", 0), 6: ("quarter", 1), 4: ("quarter", 0),
         3: ("eighth", 1), 2: ("eighth", 0), 1: ("16th", 0)}


@dataclass
class NItem:
    pos: int
    dur: int
    pitches: list[Pitch] = field(default_factory=list)   # записанная высота (или позиция ударных)
    heads: list[str] = field(default_factory=list)       # normal | x | circle-x
    parens: list[bool] = field(default_factory=list)     # головка в скобках (ghost note)
    drums: list[str] = field(default_factory=list)
    accidentals: list[str | None] = field(default_factory=list)  # sharp|flat|natural|double-sharp|flat-flat
    tie_start: bool = False
    tie_stop: bool = False
    art: str | None = None
    beams: dict[int, str] = field(default_factory=dict)
    full_bar_rest: bool = False

    @property
    def rest(self) -> bool:
        return not self.pitches

    @property
    def type(self) -> str:
        return TYPES[self.dur][0]

    @property
    def dots(self) -> int:
        return TYPES[self.dur][1]


@dataclass
class NBar:
    number: int
    items: list[NItem]
    chords: list[tuple[int, str]]
    rehearsal: str | None

    @property
    def is_rest(self) -> bool:
        return all(i.rest for i in self.items)


@dataclass
class NPart:
    part: Part
    bars: list[NBar]
    fifths: int
    clef: str
    transpose: tuple[int, int]  # (ступени, полутона) записано -> звучит со знаком минус

    @property
    def inst(self) -> Instrument:
        return self.part.inst


def written_fifths(inst: Instrument) -> int:
    if inst.is_drums:
        return 0
    tonic = Pitch(S.CONCERT_KEY[0], S.CONCERT_KEY[1], 4).transpose(*inst.written_from_concert)
    return major_key_fifths(tonic.step, tonic.alter)


def _note_ok(pos: int, d: int) -> bool:
    b = pos % 4
    if d == 16:
        return pos == 0
    if d == 12:
        return pos == 0
    if d in (8, 6):
        return pos in (0, 8)
    if d == 4:
        return b == 0
    if d == 3:
        return b == 0
    if d == 2:
        return b in (0, 1, 2) and b + d <= 4
    return d == 1


def _rest_ok(pos: int, d: int) -> bool:
    if d == 16:
        return pos == 0
    if d == 8:
        return pos in (0, 8)
    if d == 4:
        return pos % 4 == 0
    if d == 2:
        return pos % 2 == 0
    return d == 1


def split(pos: int, dur: int, rest: bool) -> list[tuple[int, int]]:
    out = []
    ok = _rest_ok if rest else _note_ok
    while dur > 0:
        for v in (16, 12, 8, 6, 4, 3, 2, 1):
            if v <= dur and ok(pos, v):
                out.append((pos, v))
                pos += v
                dur -= v
                break
    return out


def _beam(items: list[NItem]) -> None:
    for beat in range(4):
        group = [i for i in items if beat * 4 <= i.pos < beat * 4 + 4]
        runs, cur = [], []
        for it in group:
            if not it.rest and it.dur < 4:
                cur.append(it)
            else:
                if len(cur) > 1:
                    runs.append(cur)
                cur = []
        if len(cur) > 1:
            runs.append(cur)
        for run in runs:
            for k, it in enumerate(run):
                it.beams[1] = "begin" if k == 0 else "end" if k == len(run) - 1 else "continue"
            for k, it in enumerate(run):
                if it.dur != 1:
                    continue
                prev16 = k > 0 and run[k - 1].dur == 1
                next16 = k + 1 < len(run) and run[k + 1].dur == 1
                if prev16 and next16:
                    it.beams[2] = "continue"
                elif next16:
                    it.beams[2] = "begin"
                elif prev16:
                    it.beams[2] = "end"
                else:
                    it.beams[2] = "forward hook" if k == 0 else "backward hook"


ACC_NAME = {-2: "flat-flat", -1: "flat", 0: "natural", 1: "sharp", 2: "double-sharp"}


def _accidentals(items: list[NItem], keyalt: dict[int, int]) -> None:
    state: dict[tuple[int, int], int] = {}
    for it in items:
        if it.rest or it.drums:
            it.accidentals = [None] * len(it.pitches)
            continue
        accs = []
        for p in it.pitches:
            cur = state.get((p.step, p.octave), keyalt[p.step])
            if it.tie_stop:
                accs.append(None)
            else:
                accs.append(ACC_NAME[p.alter] if p.alter != cur else None)
            state[(p.step, p.octave)] = p.alter
        it.accidentals = accs


def notate(arr: Arrangement, part: Part) -> NPart:
    inst = part.inst
    fifths = written_fifths(inst)
    keyalt = key_alterations(fifths)
    bars: list[NBar] = []
    for b in range(S.BARS):
        b0, b1 = b * S.BAR_LEN, (b + 1) * S.BAR_LEN
        evs = [e for e in part.events if e.start < b1 and e.start + e.dur > b0]
        items: list[NItem] = []
        pos = 0
        for e in evs:
            s, en = max(e.start, b0) - b0, min(e.start + e.dur, b1) - b0
            if s > pos:
                for p, d in split(pos, s - pos, True):
                    items.append(NItem(p, d))
            segs = split(s, en - s, False)
            for k, (p, d) in enumerate(segs):
                it = NItem(p, d)
                if inst.is_drums:
                    # обычный удар важнее «призрачного» на той же линии
                    for dk in sorted(e.drums, key=lambda x: (parse_pitch(DRUMS[x][0]).diatonic, x == "ghost")):
                        dp = parse_pitch(DRUMS[dk][0])
                        if dp in it.pitches:
                            continue
                        it.pitches.append(dp)
                        it.heads.append(DRUMS[dk][1])
                        it.parens.append(dk == "ghost")
                        it.drums.append(dk)
                else:
                    # двойные (и тройные) знаки после транспозиции заменяем энгармонически
                    it.pitches = [simplify(pc.transpose(*inst.written_from_concert)) for pc in e.pitches]
                    it.heads = ["normal"] * len(it.pitches)
                    it.parens = [False] * len(it.pitches)
                it.tie_start = k < len(segs) - 1 or (e.start + e.dur > b1 and k == len(segs) - 1)
                it.tie_stop = k > 0 or (e.start < b0 and k == 0)
                it.art = e.art if k == 0 and not it.tie_stop and not inst.is_drums else None
                items.append(it)
            pos = en
        if pos < S.BAR_LEN:
            if pos == 0:
                items.append(NItem(0, 16, full_bar_rest=True))
            else:
                for p, d in split(pos, S.BAR_LEN - pos, True):
                    items.append(NItem(p, d))
        _beam(items)
        _accidentals(items, keyalt)
        chords = []
        if not inst.is_drums:
            segs = arr.chords[b]
            for k, c in enumerate(segs):
                chords.append((k * 8, c.transposed_symbol(*inst.written_from_concert)))
        bars.append(NBar(b + 1, items, chords, S.REHEARSAL.get(b + 1)))
    st, se = inst.written_from_concert
    return NPart(part, bars, fifths, inst.clef, (-st, -se))


def rest_groups(np: NPart) -> list[tuple[int, int]]:
    """Группы тактов для партии: (индекс первого такта, число тактов). >1 — многотактовая пауза."""
    groups: list[tuple[int, int]] = []
    i = 0
    n = len(np.bars)
    while i < n:
        if np.bars[i].is_rest:
            j = i + 1
            while j < n and np.bars[j].is_rest and np.bars[j].rehearsal is None:
                j += 1
            groups.append((i, j - i))
            i = j
        else:
            groups.append((i, 1))
            i += 1
    return groups
