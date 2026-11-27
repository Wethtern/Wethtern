"""Проверки прототипа на двух составах «Сирены»: полном и без трубы, в обоих стилях.

Запуск:  python -m unittest discover -s tests -v
"""
from __future__ import annotations

import io
import math
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from arranger import song as S
from arranger.arrange import ArrangeError, arrange
from arranger.export import bundle
from arranger.instruments import BY_ID, PRESETS
from arranger.musicxml import part_xml, score_xml
from arranger.pdf import part_pdf, score_pdf
from arranger.playback import ROLE_GAIN, articulate, performance

try:
    from lxml import etree as LET
except ImportError:  # pragma: no cover
    LET = None
try:
    from pypdf import PdfReader
except ImportError:  # pragma: no cover
    PdfReader = None

SCHEMA = Path(__file__).parent / "schema" / "musicxml_4_0.xsd"
FULL = PRESETS["sirena"]["lineup"]
NO_TPT = PRESETS["sirena_no_tpt"]["lineup"]
CASES = [("полный состав", FULL, "tpt"), ("без трубы", NO_TPT, "asx")]
STYLES = ("swing", "funk")
EXPECTED_KEY = {"tpt": 0, "asx": 1, "tsx": 0, "tb1": -2, "tb2": -2, "tba": -2, "drs": 0}
EXPECTED_TRANSPOSE = {"tpt": (-1, -2, 0), "asx": (-5, -9, 0), "tsx": (-1, -2, -1)}
EXPECTED_CLEF = {"tpt": "G", "asx": "G", "tsx": "G", "tb1": "F", "tb2": "F", "tba": "F", "drs": "percussion"}


def pdf_text(data: bytes) -> str:
    r = PdfReader(io.BytesIO(data))
    return "\n".join(p.extract_text() or "" for p in r.pages)


def sounding_at(part, t):
    return [e for e in part.events if e.start <= t < e.start + e.dur]


class MelodyAndRoles(unittest.TestCase):
    def test_melody_owner_and_preserved(self):
        ref = [(n.start, n.dur, n.pitch.midi) for n in S.melody() if n.pitch]
        for label, lineup, owner in CASES:
            for style in STYLES:
                with self.subTest(label=label, style=style):
                    arr = arrange(None, style, lineup)
                    mel = arr.melody_part
                    self.assertEqual(mel.id, owner)
                    got = [(e.start, e.dur, e.pitches[0].midi - mel.octave_shift) for e in mel.events]
                    self.assertEqual(got, ref, "мелодия должна сохраняться нота в ноту")
                    self.assertEqual([p.id for p in arr.parts], lineup)

    def test_melody_handed_over_in_order(self):
        self.assertEqual(arrange(lineup=["tsx", "tb1", "tba", "drs"]).melody_part.id, "tsx")
        self.assertEqual(arrange(lineup=["tb1", "tb2", "drs"]).melody_part.id, "tb1")
        arr = arrange(lineup=NO_TPT)
        self.assertTrue(any("мелодию играет Альт-саксофон" in w for w in arr.warnings))

    def test_melody_in_comfortable_range(self):
        for label, lineup, owner in CASES:
            arr = arrange(lineup=lineup)
            inst = BY_ID[owner]
            lo, hi = inst.melody_written_range
            for e in arr.melody_part.events:
                self.assertTrue(lo <= inst.written_midi(e.pitches[0].midi) <= hi, label)

    def test_no_wind_is_error(self):
        with self.assertRaises(ArrangeError):
            arrange(lineup=["drs"])


class Audibility(unittest.TestCase):
    """Мелодия слышна: (1) фоны всегда ниже мелодии по высоте, (2) мелодия громче,
    (3) в миксе её уровень выше суммарного уровня всего аккомпанемента."""

    def test_harmony_below_and_quieter(self):
        for label, lineup, _ in CASES:
            for style in STYLES:
                with self.subTest(label=label, style=style):
                    arr = arrange(None, style, lineup)
                    mel = arr.melody_part
                    acc = [p for p in arr.parts if p.role in ("harmony", "bass")]
                    for m in mel.events:
                        for t in range(m.start, m.start + m.dur):
                            for p in acc:
                                for e in sounding_at(p, t):
                                    self.assertLess(e.pitches[0].midi, m.pitches[0].midi,
                                                    f"{p.id} выше мелодии в такте {t // 16 + 1}")
                    for p in arr.parts:
                        if p.role == "harmony":
                            for e in p.events:
                                self.assertGreaterEqual(mel.events[0].vel - articulate(e.art, e.vel, 1)[1], 30)

    def test_melody_dominates_mix(self):
        for label, lineup, _ in CASES:
            for style in STYLES:
                with self.subTest(label=label, style=style):
                    arr = arrange(None, style, lineup)
                    perf = performance(arr)
                    mel = next(p for p in perf["parts"] if p["role"] == "melody")
                    others = [p for p in perf["parts"] if p["role"] != "melody"]
                    worst = math.inf
                    for t, d, _, v in mel["events"]:
                        probe = t + min(d, 0.05)
                        m_pow = (v / 127 * ROLE_GAIN["melody"]) ** 2
                        a_pow = 0.0
                        for p in others:
                            for t2, d2, _, v2 in p["events"]:
                                dd = 0.15 if p["role"] == "drums" else d2  # удар — короткий транзиент
                                if t2 <= probe < t2 + dd:
                                    a_pow += (v2 / 127 * p["gain"]) ** 2
                        if a_pow:
                            worst = min(worst, 10 * math.log10(m_pow / a_pow))
                    self.assertGreater(worst, 0.5, f"запас мелодии над аккомпанементом {worst:.1f} дБ")


class StyleAndHarmony(unittest.TestCase):
    def test_style_switch_keeps_melody_and_harmony_changes_accompaniment(self):
        for _, lineup, _ in CASES:
            a, b = arrange(None, "swing", lineup), arrange(None, "funk", lineup)
            self.assertEqual(a.chord_text, b.chord_text)
            ma = [(e.start, e.dur, e.pitches) for e in a.melody_part.events]
            mb = [(e.start, e.dur, e.pitches) for e in b.melody_part.events]
            self.assertEqual(ma, mb)
            for p in a.parts:
                if p.role in ("bass", "drums", "harmony"):
                    ra = [(e.start, e.dur) for e in p.events]
                    rb = [(e.start, e.dur) for e in b.part(p.id).events]
                    self.assertNotEqual(ra, rb, f"{p.id}: ритм должен меняться со стилем")
            self.assertTrue(all(e.dur == 4 for e in a.part("tba").events[:-1]), "свинг: шагающий бас четвертями")
            self.assertTrue(any(e.dur in (1, 3) for e in b.part("tba").events), "фанк: синкопы шестнадцатыми")
            self.assertIn("ride", a.part("drs").events[1].drums)
            self.assertIn("hh", b.part("drs").events[1].drums)

    def test_chord_edit_changes_bass_and_voicing_not_melody(self):
        chords = list(S.DEFAULT_CHORDS)
        chords[5] = "Db7"     # такт 6
        chords[14] = "Gm7 C7"  # такт 15
        for style in STYLES:
            base, arr = arrange(None, style, FULL), arrange(chords, style, FULL)
            self.assertEqual([(e.start, e.pitches) for e in base.melody_part.events],
                             [(e.start, e.pitches) for e in arr.melody_part.events])
            first = next(e for e in arr.part("tba").events if e.start == 5 * 16)
            self.assertEqual(first.pitches[0].pc, 1)  # D♭
            pcs = {p % 12 for p in (61, 65, 68, 71, 63)}  # Db F Ab Cb(B) Eb
            for p in arr.parts:
                if p.role == "harmony":
                    for e in p.events:
                        if 80 <= e.start < 96:
                            self.assertIn(e.pitches[0].pc, pcs)
            bar15 = [e for e in arr.part("tba").events if 224 <= e.start < 240]
            self.assertEqual(bar15[0].pitches[0].pc, 7)  # G

    def test_bad_chord_reported_by_bar(self):
        chords = list(S.DEFAULT_CHORDS)
        chords[3] = "F7xyz"
        with self.assertRaisesRegex(ArrangeError, "Такт 4"):
            arrange(chords)


class MusicXMLExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = LET.XMLSchema(LET.parse(str(SCHEMA))) if LET is not None and SCHEMA.exists() else None

    def validate(self, data: bytes):
        if self.schema is None:
            self.skipTest("нет lxml/схемы")
        doc = LET.fromstring(data.split(b"\n", 2)[2])
        ok = self.schema.validate(doc)
        self.assertTrue(ok, str(self.schema.error_log)[:500])

    def test_score_contains_selected_parts_with_transposition(self):
        for label, lineup, owner in CASES:
            for style in STYLES:
                with self.subTest(label=label, style=style):
                    arr = arrange(None, style, lineup)
                    data = score_xml(arr)
                    self.validate(data)
                    root = ET.fromstring(data)
                    names = [sp.findtext("part-name") for sp in root.iter("score-part")]
                    self.assertEqual(names, [BY_ID[i].name for i in lineup])
                    for pid_xml, iid in zip([p.get("id") for p in root.findall("part")], lineup):
                        part = root.find(f"part[@id='{pid_xml}']")
                        m1 = part.find("measure[@number='1']")
                        self.assertEqual(int(m1.findtext("attributes/key/fifths")), EXPECTED_KEY[iid])
                        self.assertEqual(m1.findtext("attributes/clef/sign"), EXPECTED_CLEF[iid])
                        tr = m1.find("attributes/transpose")
                        if iid in EXPECTED_TRANSPOSE:
                            d, c, o = EXPECTED_TRANSPOSE[iid]
                            self.assertEqual((int(tr.findtext("diatonic")), int(tr.findtext("chromatic")),
                                              int(tr.findtext("octave-change") or 0)), (d, c, o))
                        else:
                            self.assertIsNone(tr)
                        marks = {m.get("number"): m.findtext(".//rehearsal") for m in part.findall("measure")
                                 if m.find(".//rehearsal") is not None}
                        self.assertEqual(marks, {"1": "A", "9": "B"})
                        self.assertEqual(len(part.findall("measure")), 16)
                    if owner != "tpt":
                        self.assertIn("Мелодия (вместо трубы)", data.decode())

    def test_written_pitch_equals_concert_plus_interval(self):
        arr = arrange(lineup=NO_TPT)
        root = ET.fromstring(part_xml(arr, "asx"))
        steps = "CDEFGAB"
        pcs = [0, 2, 4, 5, 7, 9, 11]
        written = [12 * (int(n.findtext("pitch/octave")) + 1) + pcs[steps.index(n.findtext("pitch/step"))]
                   + int(n.findtext("pitch/alter") or 0) for n in root.iter("note")
                   if n.find("pitch") is not None and n.find("tie[@type='stop']") is None]
        concert = [e.pitches[0].midi for e in arr.melody_part.events]
        self.assertEqual(written, [c + 9 for c in concert])

    def test_part_files_have_multirests(self):
        for style in STYLES:
            arr = arrange(None, style, NO_TPT)
            for p in arr.parts:
                data = part_xml(arr, p.id)
                self.validate(data)
                root = ET.fromstring(data)
                mr = {m.get("number"): int(m.findtext(".//multiple-rest"))
                      for m in root.iter("measure") if m.find(".//multiple-rest") is not None}
                if p.role == "harmony":
                    self.assertEqual(mr, {"1": 4}, p.id)
                else:
                    self.assertEqual(mr, {}, p.id)


@unittest.skipIf(PdfReader is None, "нет pypdf")
class PDFExport(unittest.TestCase):
    def test_score_pdf_lists_only_selected(self):
        for label, lineup, owner in CASES:
            for style in STYLES:
                with self.subTest(label=label, style=style):
                    arr = arrange(None, style, lineup)
                    data = score_pdf(arr)
                    self.assertTrue(data.startswith(b"%PDF"))
                    txt = pdf_text(data)
                    for i in lineup:
                        self.assertIn(BY_ID[i].short, txt)
                    if "tpt" not in lineup:
                        self.assertNotIn("Тр.", txt)
                        self.assertNotIn("Труба", txt)
                    self.assertIn(f"Мелодия: {BY_ID[owner].name.split(' in')[0]}", txt)

    def test_part_pdfs(self):
        for label, lineup, owner in CASES:
            arr = arrange(None, "swing", lineup)
            for p in arr.parts:
                with self.subTest(label=label, part=p.id):
                    txt = pdf_text(part_pdf(arr, p.id))
                    self.assertIn(p.inst.name.split(" in")[0], txt)
                    self.assertIn("A", txt)
                    self.assertIn("B", txt)
                    if p.inst.transposing:
                        self.assertIn("Транспонирующий инструмент", txt)
                    if p.role == "harmony":
                        self.assertRegex(txt, r"(?m)^4$", "многотактовая пауза «4» в начале партии")
                    if p.id == owner and owner != "tpt":
                        self.assertIn("мелодия (вместо трубы)", txt)


class Bundle(unittest.TestCase):
    def test_zip_has_exactly_selected_parts(self):
        for label, lineup, _ in CASES:
            arr = arrange(None, "funk", lineup)
            z = zipfile.ZipFile(io.BytesIO(bundle(arr)))
            names = z.namelist()
            pdfs = [n for n in names if "/parts/" in n and n.endswith(".pdf")]
            xmls = [n for n in names if "/parts/" in n and n.endswith(".musicxml")]
            self.assertEqual(len(pdfs), len(lineup), label)
            self.assertEqual(len(xmls), len(lineup), label)
            self.assertEqual(any("Trumpet" in n for n in names), "tpt" in lineup)
            for req in ("score.musicxml", "score.pdf", "arrangement.mid", "README.txt"):
                self.assertTrue(any(n.endswith(req) for n in names), req)


class Regressions(unittest.TestCase):
    """Исправления после ревью: финальный такт с двумя аккордами, A#7, пустой аккорд, ghost notes."""

    def test_second_chord_of_last_bar_sounds(self):
        chords = list(S.DEFAULT_CHORDS)
        chords[15] = "Bb6 Eb7"
        eb7 = {3, 7, 10, 1, 5}  # Eb G Bb Db (+F)
        for style in STYLES:
            for _, lineup, _ in CASES:
                with self.subTest(style=style, lineup=len(lineup)):
                    arr = arrange(chords, style, lineup)
                    for p in arr.parts:
                        if p.role in ("harmony", "bass"):
                            third_beat = [e for e in p.events if e.start == 15 * 16 + 8]
                            self.assertTrue(third_beat, f"{p.id}: нет звука на 3-й доле такта 16")
                            self.assertIn(third_beat[0].pitches[0].pc, eb7)
                            self.assertFalse([e for e in p.events if e.start < 248 < e.start + e.dur],
                                             f"{p.id}: первый аккорд не должен тянуться через 3-ю долю")
                    self.assertTrue(any(e.start == 248 for e in arr.part("drs").events))
                    self.assertTrue(any(e.start == 248 for e in arr.part("tba").events))
                    data = score_xml(arr)
                    self.assertIn(b"<root-step>E</root-step>", data)

    def test_last_bar_single_chord_unchanged(self):
        arr = arrange(None, "swing", FULL)
        self.assertEqual([(e.start, e.dur) for e in arr.part("tba").events if e.start >= 240], [(240, 16)])

    def test_sharp_roots_export_everywhere(self):
        """Все корни (в т.ч. A#, D#, G#, B#, E#, Cb, Fb) × все типы → MusicXML и PDF всех партий."""
        from arranger.theory import QUALITIES
        roots = ["C", "C#", "Db", "D", "D#", "Eb", "E", "E#", "Fb", "F", "F#", "Gb", "G", "G#",
                 "Ab", "A", "A#", "Bb", "B", "B#", "Cb"]
        quals = [q for q in QUALITIES if q != "maj"]
        combos = [r + q for r in roots for q in quals]
        for start in range(0, len(combos), 16):
            chunk = (combos[start:start + 16] + S.DEFAULT_CHORDS)[:16]
            chunk[14] = f"{chunk[14]} {chunk[13]}/{roots[start % len(roots)]}"
            arr = arrange(chunk, "funk", FULL)
            data = score_xml(arr)
            alters = [int(a.text) for a in ET.fromstring(data).iter("alter")]
            self.assertTrue(all(abs(a) <= 1 for a in alters), "в нотах не должно быть дубль-знаков")
            if LET is not None and SCHEMA.exists():
                schema = LET.XMLSchema(LET.parse(str(SCHEMA)))
                self.assertTrue(schema.validate(LET.fromstring(data.split(b"\n", 2)[2])), str(schema.error_log)[:300])
            for p in arr.parts:
                part_xml(arr, p.id)
                if start % 64 == 0:
                    part_pdf(arr, p.id)
            harm = [h.findtext("root/root-step") + (h.findtext("root/root-alter") or "")
                    for h in ET.fromstring(data).iter("harmony")]
            self.assertTrue(all(not a.endswith(("2", "-2")) for a in harm), harm)
        arr = arrange(["A#7"] * 16, "swing", NO_TPT)
        alto = ET.fromstring(part_xml(arr, "asx"))
        h = next(alto.iter("harmony"))
        self.assertEqual((h.findtext("root/root-step"), h.findtext("root/root-alter")), ("G", None))
        bundle(arr)
        score_pdf(arr)

    def test_empty_chord_is_error_with_bar_number(self):
        chords = list(S.DEFAULT_CHORDS)
        chords[6] = "   "
        with self.assertRaisesRegex(ArrangeError, "Такт 7: аккорд не указан"):
            arrange(chords)

    def test_ghost_notes_in_parentheses(self):
        arr = arrange(None, "funk", FULL)
        root = ET.fromstring(part_xml(arr, "drs"))
        heads = [n.find("notehead") for n in root.iter("note") if n.find("unpitched") is not None]
        ghosts = [h for h in heads if h is not None and h.get("parentheses") == "yes"]
        self.assertGreaterEqual(len(ghosts), 20)
        self.assertTrue(all(h.text == "normal" for h in ghosts))
        # ghost всегда на линии малого барабана (C5), обычный малый — без скобок
        for n in root.iter("note"):
            h = n.find("notehead")
            if h is not None and h.get("parentheses") == "yes":
                self.assertEqual(n.findtext("unpitched/display-step") + n.findtext("unpitched/display-octave"), "C5")
        snare_plain = [n for n in root.iter("note") if n.findtext("unpitched/display-step") == "C"
                       and n.find("notehead") is None]
        self.assertGreaterEqual(len(snare_plain), 20)


if __name__ == "__main__":
    unittest.main()
