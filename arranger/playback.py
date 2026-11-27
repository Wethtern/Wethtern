"""Исполнение: перевод нотных событий в звучащие (свинговые восьмые, артикуляция, баланс) и MIDI."""
from __future__ import annotations

import math
import struct

from . import song as S
from .arrange import STYLES, Arrangement, ROLE_NAMES
from .instruments import DRUMS

# Громкость партий в миксе: мелодия — впереди, фоны — тише.
ROLE_GAIN = {"melody": 1.0, "harmony": 0.35, "bass": 0.65, "drums": 0.45}


def swing_beats(u: float, swing: bool) -> float:
    """Позиция (в шестнадцатых) -> доли с учётом свинга 2:1 для восьмых."""
    b = u / 4
    if not swing:
        return b
    beat = math.floor(b)
    f = b - beat
    f = f * (2 / 3) / 0.5 if f <= 0.5 else 2 / 3 + (f - 0.5) * (1 / 3) / 0.5
    return beat + f


def articulate(art: str | None, vel: int, length: float) -> tuple[float, int]:
    if art == "staccato":
        return min(length * 0.45, 0.3), vel + 4
    if art == "accent":
        return length * 0.85, vel + 14
    if art == "marcato":
        return length * 0.6, vel + 18
    if art == "tenuto":
        return length * 0.98, vel + 2
    return length * 0.92, vel


def performance(arr: Arrangement) -> dict:
    st = STYLES[arr.style]
    spb = 60.0 / arr.tempo
    parts = []
    for p in arr.parts:
        evs = []
        for e in p.events:
            t0 = swing_beats(e.start, st["swing"])
            t1 = swing_beats(e.start + e.dur, st["swing"])
            if p.role == "drums":
                for k in e.drums:
                    gm = DRUMS[k][2]
                    evs.append([round(t0 * spb, 4), round(0.25 * spb, 4), gm, min(127, max(1, _drum_vel(k, e)))])
                continue
            length, vel = articulate(e.art, e.vel, t1 - t0)
            for pc in e.pitches:
                evs.append([round(t0 * spb, 4), round(length * spb, 4), pc.midi, min(127, vel)])
        parts.append({
            "id": p.id, "name": p.inst.name, "role": p.role, "roleName": ROLE_NAMES[p.role],
            "program": p.inst.midi_program, "gain": ROLE_GAIN[p.role], "events": evs,
        })
    return {
        "tempo": arr.tempo, "style": arr.style, "secondsPerBeat": spb,
        "barSeconds": [round(b * 4 * spb, 4) for b in range(S.BARS + 1)],
        "totalSeconds": round(S.BARS * 4 * spb + 1.5, 3), "parts": parts,
    }


def _drum_vel(k: str, e) -> int:
    from .arrange import DRUM_VEL
    return DRUM_VEL[k] + (8 if e.art == "accent" and k == "snare" else 0)


# --- MIDI (SMF type 1) ---------------------------------------------------------

def _vlq(n: int) -> bytes:
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def _track(events: list[tuple[int, bytes]]) -> bytes:
    events.sort(key=lambda x: (x[0], x[1][0] & 0xF0 == 0x90))
    data, last = b"", 0
    for t, msg in events:
        data += _vlq(t - last) + msg
        last = t
    data += _vlq(0) + b"\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(data)) + data


def midi_file(arr: Arrangement, part_ids: list[str] | None = None) -> bytes:
    ppq = 480
    perf = performance(arr)
    spb = perf["secondsPerBeat"]
    tempo_us = int(spb * 1_000_000)
    conductor = [(0, b"\xff\x51\x03" + tempo_us.to_bytes(3, "big")),
                 (0, b"\xff\x58\x04\x04\x02\x18\x08")]
    tracks = [_track(conductor)]
    ch = 0
    for p in perf["parts"]:
        if part_ids and p["id"] not in part_ids:
            continue
        drums = p["role"] == "drums"
        c = 9 if drums else ch
        if not drums:
            ch += 1
            if ch == 9:
                ch += 1
        name = p["name"].encode("utf-8")
        evs = [(0, b"\xff\x03" + _vlq(len(name)) + name)]
        if not drums:
            evs.append((0, bytes([0xC0 | c, p["program"] - 1])))
        for t, d, note, vel in p["events"]:
            v = max(1, min(127, int(vel * (0.75 + 0.25 * p["gain"]))))
            on = int(round(t / spb * ppq))
            off = on + max(1, int(round(d / spb * ppq)))
            evs.append((on, bytes([0x90 | c, note, v])))
            evs.append((off, bytes([0x80 | c, note, 0])))
        tracks.append(_track(evs))
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), ppq)
    return header + b"".join(tracks)
