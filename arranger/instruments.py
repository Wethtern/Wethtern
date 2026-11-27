"""Состав оркестра: транспозиция, ключи, диапазоны, звук."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Instrument:
    id: str
    name: str            # полное имя в партитуре
    short: str           # сокращение для систем
    file_name: str       # имя файла партии (латиница)
    clef: str            # "treble" | "bass" | "percussion"
    # Транспозиция «записано = звучит + интервал»: (ступени, полутона)
    written_from_concert: tuple[int, int]
    transposition_label: str
    concert_range: tuple[int, int]        # MIDI, звучащий диапазон для аккомпанемента
    melody_written_range: tuple[int, int]  # удобная тесситура мелодии (в записи)
    midi_program: int                      # GM (1..128)
    melody_priority: int                   # кто берёт мелодию при отсутствии трубы
    is_drums: bool = False

    @property
    def transposing(self) -> bool:
        return self.written_from_concert != (0, 0)

    def written_midi(self, concert_midi: int) -> int:
        return concert_midi + self.written_from_concert[1]


INSTRUMENTS: list[Instrument] = [
    Instrument("tpt", "Труба in B♭", "Тр.", "Trumpet_in_Bb", "treble", (1, 2), "in B♭",
               (54, 82), (60, 84), 57, 1),
    Instrument("asx", "Альт-саксофон in E♭", "А.-сакс.", "Alto_Sax_in_Eb", "treble", (5, 9), "in E♭",
               (49, 77), (58, 89), 66, 2),
    Instrument("tsx", "Тенор-саксофон in B♭", "Т.-сакс.", "Tenor_Sax_in_Bb", "treble", (8, 14), "in B♭",
               (44, 70), (60, 86), 67, 3),
    Instrument("tb1", "Тромбон 1", "Тбн. 1", "Trombone_1", "bass", (0, 0), "",
               (45, 67), (43, 70), 58, 4),
    Instrument("tb2", "Тромбон 2", "Тбн. 2", "Trombone_2", "bass", (0, 0), "",
               (40, 63), (43, 70), 58, 5),
    Instrument("tba", "Туба", "Туба", "Tuba", "bass", (0, 0), "",
               (28, 55), (36, 58), 59, 6),
    Instrument("drs", "Ударная установка", "Уд.", "Drum_Set", "percussion", (0, 0), "",
               (0, 127), (0, 127), 1, 99, is_drums=True),
]
BY_ID = {i.id: i for i in INSTRUMENTS}
ORDER = [i.id for i in INSTRUMENTS]

# Состав «Сирены» — полный состав по умолчанию.
PRESETS = {
    "sirena": {"name": "«Сирена» — полный состав", "lineup": ORDER[:]},
    "sirena_no_tpt": {"name": "«Сирена» без трубы", "lineup": [i for i in ORDER if i != "tpt"]},
}

# Ударные: ключ -> (нотная ступень на 5-линейном стане, форма головки, GM-номер, имя)
DRUMS = {
    "kick": ("F4", "normal", 36, "Бас-барабан"),
    "snare": ("C5", "normal", 38, "Малый барабан"),
    "ghost": ("C5", "normal", 38, "Малый (призрачная)"),
    "hh": ("G5", "x", 42, "Хай-хэт закрытый"),
    "hhopen": ("G5", "circle-x", 46, "Хай-хэт открытый"),
    "hhpedal": ("D4", "x", 44, "Хай-хэт педаль"),
    "ride": ("F5", "x", 51, "Райд"),
    "crash": ("A5", "x", 49, "Крэш"),
    "tom": ("E5", "normal", 48, "Том"),
    "floortom": ("A4", "normal", 43, "Напольный том"),
}
