"""Тестовая мелодия на 16 тактов (концертный строй, B♭ мажор) и гармония по умолчанию."""
from __future__ import annotations

from dataclasses import dataclass

from .theory import Pitch, parse_pitch

TITLE = "Сиреневый блюз"
SUBTITLE = "тестовая мелодия, 16 тактов"
BARS = 16
BAR_LEN = 16          # такт 4/4 в шестнадцатых
CONCERT_KEY = (6, -1)  # B♭ мажор: (ступень, альтерация)
REHEARSAL = {1: "A", 9: "B"}   # номер такта -> буква

DEFAULT_CHORDS = [
    "Bb6", "Gm7", "Cm7", "F7",
    "Bb7", "Eb7", "Bb6", "F7",
    "Dm7", "G7", "Cm7", "F7",
    "Bb6", "Eb7", "Cm7 F7", "Bb6",
]

# Мелодия: «высота:длительность в восьмых», r = пауза. Один такт = 8 восьмых.
_MELODY_TEXT = [
    "D5:2 F5:2 D5:1 C5:1 Bb4:2",
    "G4:3 Bb4:1 D5:4",
    "Eb5:2 D5:1 C5:1 Bb4:2 G4:2",
    "A4:6 r:2",
    "D5:2 F5:2 Ab5:2 F5:2",
    "G5:3 F5:1 Eb5:2 Db5:2",
    "D5:1 C5:1 Bb4:1 G4:1 F4:4",
    "r:2 A4:1 C5:1 Eb5:2 r:1 F5:1",
    "F5:4 E5:2 D5:2",
    "B4:3 D5:1 F5:2 G5:2",
    "Eb5:6 D5:1 C5:1",
    "A4:2 C5:2 Eb5:2 r:2",
    "D5:3 C5:1 D5:2 F5:2",
    "G5:2 F5:1 Eb5:1 Db5:2 Bb4:2",
    "C5:2 Eb5:2 A4:2 C5:2",
    "Bb4:8",
]


@dataclass(frozen=True)
class MelodyNote:
    start: int        # в шестнадцатых от начала пьесы
    dur: int
    pitch: Pitch | None


def melody() -> list[MelodyNote]:
    notes = []
    for bar, text in enumerate(_MELODY_TEXT):
        pos = bar * BAR_LEN
        for tok in text.split():
            name, dur = tok.split(":")
            d = int(dur) * 2
            notes.append(MelodyNote(pos, d, None if name == "r" else parse_pitch(name)))
            pos += d
        assert pos == (bar + 1) * BAR_LEN, f"такт {bar + 1} не заполнен"
    return notes
