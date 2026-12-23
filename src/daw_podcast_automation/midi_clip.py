"""Transfer a performance interval to a constant-tempo Logic song."""
from __future__ import annotations

import math
from collections import defaultdict, deque
from pathlib import Path

import mido


def _timed_tracks(file):
    if file.type == 2 or file.ticks_per_beat <= 0:
        raise ValueError("Se necesita MIDI de tipo 0 o 1 con una rejilla de pulsos.")
    events = []
    for index, track in enumerate(file.tracks):
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type in ("note_on", "note_off", "control_change", "set_tempo", "pitchwheel", "polytouch", "aftertouch"):
                events.append((tick, index, msg))
    tracks = [[] for _ in file.tracks]
    tempo, previous, elapsed = 500000, 0, 0.
    for tick, index, msg in sorted(events, key=lambda e: e[0]):
        elapsed += mido.tick2second(tick - previous, file.ticks_per_beat, tempo)
        previous = tick
        if msg.type == "set_tempo":
            tempo = msg.tempo
        elif msg.type != "control_change" or msg.control in (1, 11, 64):
            tracks[index].append((elapsed, msg.copy(time=0)))
    return tracks


def _interval(events, start, end, ticks, length):
    held = defaultdict(deque)
    state = {}
    carried = []
    output = []
    for seconds, msg in events:
        # A release at the left edge does not belong to this fragment.
        if seconds >= end - 1e-9:
            break
        if abs(seconds - start) < 1e-9:
            seconds = start
        if seconds < start and msg.type in ("control_change", "pitchwheel"):
            state[msg.channel, getattr(msg, "control", None)] = msg
            continue
        if msg.type == "note_on" and msg.velocity:
            held[msg.channel, msg.note].append((seconds, msg))
        elif msg.type in ("note_off", "note_on"):
            notes = held[msg.channel, msg.note]
            if not notes:
                continue
            onset, attack = notes.popleft()
            if seconds <= start and onset < start:
                continue
            if onset < start:
                carried.append((onset, attack))
        if seconds >= start:
            output.append((min(length-1, round((seconds-start)*ticks)), msg))
    for (channel, note), notes in held.items():
        for onset, msg in notes:
            if onset < start:
                carried.append((onset, msg))
            output.append((length, mido.Message("note_off", note=note, velocity=0, channel=channel)))
    output = [(0, msg) for _, msg in sorted(carried, key=lambda pair: pair[0])] + output
    channels = sorted({m.channel for _, m in output if m.type == "note_on" and m.velocity})
    if not channels:
        return []
    # Anchor the clip at bar one even when the first note has a long lead-in.
    initial = [(0, m) for m in state.values()]
    for channel in channels:
        pedal = mido.Message("control_change", channel=channel, control=64, value=0)
        if (channel, 64) not in state:
            initial.append((0, pedal))
        output.append((length, pedal))
    return initial + sorted(output, key=lambda pair: pair[0])


def extract_clip(source: Path, destination: Path, start: float, end: float,
                 *, bpm=120., offset=0.) -> dict:
    if (not all(math.isfinite(x) for x in (start, end, bpm, offset)) or start + offset < 0
            or not 0 < end - start <= 900 or not 20 <= bpm <= 400):
        raise ValueError("Comprueba el intervalo, el desfase y el tempo del proyecto musical.")
    file = mido.MidiFile(source, charset="latin1")
    result = mido.MidiFile(type=1, ticks_per_beat=960)
    tempo = mido.bpm2tempo(bpm)
    ticks = result.ticks_per_beat * 1_000_000 / tempo
    length = max(1, round((end-start)*ticks))
    conductor = result.add_track()
    conductor.append(mido.MetaMessage("set_tempo", tempo=tempo))
    conductor.append(mido.MetaMessage("end_of_track", time=length))
    seen = {}
    tracks = []
    for index, events in enumerate(_timed_tracks(file)):
        clip = _interval(events, start+offset, end+offset, ticks, length)
        if not clip:
            continue
        name = file.tracks[index].name.strip() or f"Instrumento {index+1}"
        signature = tuple((t, m.bin().hex()) for t, m in clip)
        if signature in seen:
            seen[signature]["duplicates"].append(name)
            continue
        label = f"MIDI {len(tracks)+1:02} " + name[:46]
        track = result.add_track(label)
        last = 0
        for tick, msg in clip:
            track.append(msg.copy(time=tick-last))
            last = tick
        attacks = [t for t, m in clip if m.type == "note_on" and m.velocity]
        item = dict(name=label, notes=len(attacks), first_seconds=attacks[0]/ticks, duplicates=[])
        seen[signature] = item
        tracks.append(item)
    if not tracks:
        raise ValueError("No hay notas MIDI en el intervalo. Revisa las regiones, el mute y el desfase.")
    with destination.open("xb") as stream:
        result.save(file=stream)
    return dict(start=start, end=end, offset=offset, bpm=bpm, tracks=tracks)
