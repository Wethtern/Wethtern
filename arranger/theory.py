"""Базовая теория: высоты с правильной орфографией, интервалы, аккорды, тональности."""
from __future__ import annotations

import re
from dataclasses import dataclass

STEPS = "CDEFGAB"
STEP_PC = (0, 2, 4, 5, 7, 9, 11)


@dataclass(frozen=True, order=True)
class Pitch:
    """Высота с записью: ступень (0=C..6=B), альтерация, октава (научная нотация)."""

    step: int
    alter: int
    octave: int

    @property
    def midi(self) -> int:
        return 12 * (self.octave + 1) + STEP_PC[self.step] + self.alter

    @property
    def diatonic(self) -> int:
        return self.step + 7 * self.octave

    @property
    def pc(self) -> int:
        return self.midi % 12

    def transpose(self, steps: int, semis: int) -> "Pitch":
        d = self.diatonic + steps
        ns, no = d % 7, d // 7
        base = 12 * (no + 1) + STEP_PC[ns]
        return Pitch(ns, self.midi + semis - base, no)

    @property
    def name(self) -> str:
        acc = {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}.get(self.alter, "?")
        return f"{STEPS[self.step]}{acc}{self.octave}"

    def __str__(self) -> str:  # pragma: no cover - для отладки
        return self.name


def parse_pitch(s: str) -> Pitch:
    m = re.fullmatch(r"([A-G])(bb|b|##|#)?(-?\d)", s)
    if not m:
        raise ValueError(f"Неверная высота: {s}")
    alter = {None: 0, "b": -1, "bb": -2, "#": 1, "##": 2}[m.group(2)]
    return Pitch(STEPS.index(m.group(1)), alter, int(m.group(3)))


def pitch_with_step_near(step: int, alter: int, target_midi: int) -> Pitch:
    """Звук класса (step, alter) в октаве, ближайшей к target_midi."""
    best = None
    for octv in range(-1, 9):
        p = Pitch(step, alter, octv)
        if best is None or abs(p.midi - target_midi) < abs(best.midi - target_midi):
            best = p
    return best


def pitch_at_or_below(step: int, alter: int, limit_midi: int) -> Pitch:
    """Самый высокий звук класса (step, alter), не выше limit_midi."""
    p = pitch_with_step_near(step, alter, limit_midi)
    while p.midi > limit_midi:
        p = Pitch(p.step, p.alter, p.octave - 1)
    while Pitch(p.step, p.alter, p.octave + 1).midi <= limit_midi:
        p = Pitch(p.step, p.alter, p.octave + 1)
    return p


# --- тональности -----------------------------------------------------------

_FIFTHS_BY_STEP = {0: 0, 1: 2, 2: 4, 3: -1, 4: 1, 5: 3, 6: 5}


def major_key_fifths(step: int, alter: int) -> int:
    return _FIFTHS_BY_STEP[step] + 7 * alter


def key_alterations(fifths: int) -> dict[int, int]:
    """Ключевые знаки: ступень -> альтерация."""
    sharps = [3, 0, 4, 1, 5, 2, 6]  # F C G D A E B
    res = {s: 0 for s in range(7)}
    if fifths > 0:
        for s in sharps[:fifths]:
            res[s] = 1
    elif fifths < 0:
        for s in list(reversed(sharps))[: -fifths]:
            res[s] = -1
    return res


# --- аккорды ---------------------------------------------------------------

# Интервалы как (ступени, полутона) от основного тона.
R, m3, M3, P4, d5, P5, A5, M6, d7, m7, M7 = (
    (0, 0), (2, 3), (2, 4), (3, 5), (4, 6), (4, 7), (4, 8), (5, 9), (6, 9), (6, 10), (6, 11))
m9, M9, M13 = (1, 1), (1, 2), (5, 9)

# суффикс -> (интервалы [3-я, 5-я, 7-я/6-я], натяжения, вид MusicXML, текст)
QUALITIES: dict[str, tuple] = {
    "": ([M3, P5], [], "major"),
    "maj": ([M3, P5], [], "major"),
    "6": ([M3, P5, M6], [M9], "major-sixth"),
    "69": ([M3, P5, M6], [M9], "major-sixth"),
    "maj7": ([M3, P5, M7], [M9], "major-seventh"),
    "M7": ([M3, P5, M7], [M9], "major-seventh"),
    "maj9": ([M3, P5, M7], [M9], "major-ninth"),
    "m": ([m3, P5], [], "minor"),
    "m6": ([m3, P5, M6], [M9], "minor-sixth"),
    "m7": ([m3, P5, m7], [M9], "minor-seventh"),
    "m9": ([m3, P5, m7], [M9], "minor-ninth"),
    "mmaj7": ([m3, P5, M7], [M9], "major-minor"),
    "7": ([M3, P5, m7], [M9], "dominant"),
    "9": ([M3, P5, m7], [M9], "dominant-ninth"),
    "13": ([M3, P5, m7], [M9, M13], "dominant-13th"),
    "7b9": ([M3, P5, m7], [m9], "dominant"),
    "7#5": ([M3, A5, m7], [], "augmented-seventh"),
    "7sus4": ([P4, P5, m7], [M9], "dominant"),
    "sus4": ([P4, P5], [], "suspended-fourth"),
    "m7b5": ([m3, d5, m7], [], "half-diminished"),
    "dim": ([m3, d5], [], "diminished"),
    "dim7": ([m3, d5, d7], [], "diminished-seventh"),
    "aug": ([M3, A5], [], "augmented"),
}
ALIASES = {"-": "m", "-7": "m7", "-6": "m6", "mi7": "m7", "min7": "m7", "min": "m", "Δ": "maj7",
           "Δ7": "maj7", "ø": "m7b5", "ø7": "m7b5", "o": "dim", "o7": "dim7", "+": "aug", "dom7": "7"}


@dataclass(frozen=True)
class Chord:
    symbol: str
    root_step: int
    root_alter: int
    quality: str
    bass_step: int
    bass_alter: int

    def interval_pc(self, iv) -> tuple[int, int]:
        p = Pitch(self.root_step, self.root_alter, 4).transpose(*iv)
        return p.step, p.alter

    @property
    def core(self):
        return QUALITIES[self.quality][0]

    @property
    def tensions(self):
        return QUALITIES[self.quality][1]

    @property
    def kind(self) -> str:
        return QUALITIES[self.quality][2]

    def root(self) -> tuple[int, int]:
        return self.root_step, self.root_alter

    def third(self):
        return self.interval_pc(self.core[0])

    def fifth(self):
        return self.interval_pc(self.core[1])

    def seventh(self):
        """7-я (или 6-я) ступень, если есть, иначе квинта."""
        return self.interval_pc(self.core[2]) if len(self.core) > 2 else self.fifth()

    def has_seventh(self) -> bool:
        return len(self.core) > 2

    def tones(self) -> list[tuple[int, int]]:
        res = [self.root()] + [self.interval_pc(i) for i in self.core]
        return res

    def voicing_priority(self) -> list[tuple[int, int]]:
        """Порядок важности звуков для голосоведения духовых: 3, 7, 5, натяжения, тоника."""
        third = self.third()
        order = [third]
        if self.has_seventh():
            order.append(self.seventh())
        order.append(self.fifth())
        order += [self.interval_pc(t) for t in self.tensions]
        order.append(self.root())
        out = []
        for t in order:
            if t not in out:
                out.append(t)
        return out

    def scale_tone(self, degree_iv) -> tuple[int, int]:
        return self.interval_pc(degree_iv)

    def transposed(self, steps: int, semis: int) -> "Chord":
        """Аккорд в строе инструмента; дубль-диезы/бемоли в символе заменяются энгармонически (F## -> G)."""
        r = simplify(Pitch(self.root_step, self.root_alter, 4).transpose(steps, semis), True)
        b = simplify(Pitch(self.bass_step, self.bass_alter, 4).transpose(steps, semis), True)
        slash = (self.bass_step, self.bass_alter) != (self.root_step, self.root_alter)
        sym = pc_name(r.step, r.alter) + self.symbol_suffix + (f"/{pc_name(b.step, b.alter)}" if slash else "")
        return Chord(sym, r.step, r.alter, self.quality, b.step, b.alter)

    def transposed_symbol(self, steps: int, semis: int) -> str:
        return self.transposed(steps, semis).symbol

    @property
    def symbol_suffix(self) -> str:
        return "" if self.quality == "maj" else self.quality


def simplify(p: Pitch, symbols: bool = False) -> Pitch:
    """Убирает дубль-знаки (F## -> G, Ebb -> D); для символов аккордов ещё B#/E#/Cb/Fb -> C/F/B/E."""
    while abs(p.alter) > 1:
        p = Pitch(p.step, p.alter, p.octave).transpose(1 if p.alter > 0 else -1, 0)
    if symbols and ((p.alter == 1 and p.step in (2, 6)) or (p.alter == -1 and p.step in (0, 3))):
        p = p.transpose(1 if p.alter > 0 else -1, 0)
    return p


def pc_name(step: int, alter: int) -> str:
    return STEPS[step] + {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}[alter]


def pretty(symbol: str) -> str:
    """Символ аккорда для отображения: b -> ♭, # -> ♯."""
    return re.sub(r"(?<=[A-G])b", "♭", symbol).replace("#", "♯").replace("b9", "♭9").replace("b5", "♭5")


def parse_chord(sym: str) -> Chord:
    s = sym.strip().replace("♭", "b").replace("♯", "#")
    m = re.fullmatch(r"([A-G])(bb|b|##|#)?([^/]*)(?:/([A-G])(bb|b|##|#)?)?", s)
    if not m:
        raise ValueError(f"Не удалось разобрать аккорд «{sym}»")
    q = m.group(3)
    q = ALIASES.get(q, q)
    if q not in QUALITIES:
        raise ValueError(f"Неизвестный тип аккорда «{m.group(3)}» в «{sym}»")
    acc = {None: 0, "b": -1, "bb": -2, "#": 1, "##": 2}
    rs, ra = STEPS.index(m.group(1)), acc[m.group(2)]
    if m.group(4):
        bs, ba = STEPS.index(m.group(4)), acc[m.group(5)]
    else:
        bs, ba = rs, ra
    norm = pc_name(rs, ra) + ("" if q == "maj" else q) + (f"/{pc_name(bs, ba)}" if m.group(4) else "")
    return Chord(norm, rs, ra, q, bs, ba)


def parse_bar_chords(text: str) -> list[Chord]:
    """Строка такта: один аккорд на весь такт или два (по половине такта)."""
    parts = text.split()
    if not parts:
        raise ValueError("аккорд не указан")
    if len(parts) > 2:
        raise ValueError("в такте должен быть один или два аккорда")
    return [parse_chord(p) for p in parts]
