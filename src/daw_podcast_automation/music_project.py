"""Prepare a self-contained performance timeline for Logic's FCPXML importer."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path


def music_project(work: Path, destination: Path, report: dict, title: str):
    import numpy as np
    import soundfile as sf

    rate, frames = report["rate"], report["frames"]
    duration = f"{frames}/{rate}s"
    root = ET.Element("fcpxml", version="1.8")
    resources = ET.SubElement(root, "resources")
    ET.SubElement(resources, "format", id="r1", name="FFVideoFormat1080p25",
                  frameDuration="1/25s", width="1920", height="1080")
    project = ET.SubElement(root, "project", name=title)
    sequence = ET.SubElement(project, "sequence", format="r1", duration=duration,
                             tcStart="0s", tcFormat="NDF", audioLayout="stereo", audioRate="48k")
    gap = ET.SubElement(ET.SubElement(sequence, "spine"), "gap", name="Audio", start="0s",
                        offset="0s", duration=duration)
    folder = work / "Logic"
    folder.mkdir()
    layers = [track for track in report["tracks"] if track["gain_db"] is not None]
    # Apply the same safety trim to all channels to preserve the balance.
    peak = max((track["pcm"]["peak_dbfs"] + track["gain_db"] + report["trim_db"]
                for track in layers if track["pcm"]["peak_dbfs"] is not None), default=-4)
    report["logic_safety_trim_db"] = min(0, -.1 - peak)
    for lane, track in enumerate(layers, 1):
        source = work / track["file"]
        path = folder / source.name
        gain = 10 ** ((track["gain_db"] + report["trim_db"] + report["logic_safety_trim_db"]) / 20)
        # Bake the static trim and fades, not the podcast's dynamics or limiter.
        with sf.SoundFile(source) as audio, sf.SoundFile(path, "x", rate, 2, subtype="PCM_24") as stem:
            if audio.samplerate != rate or len(audio) != frames or audio.channels not in (1, 2):
                raise ValueError(f"Comprueba los tiempos de {source.name}.")
            for samples in audio.blocks(blocksize=rate, dtype="float32", always_2d=True):
                idx = np.arange(stem.tell(), stem.tell()+len(samples))
                samples *= gain
                for key, positions in (("fade_in", idx), ("fade_out", frames - 1 - idx)):
                    count = round(rate * report[key])
                    if count:
                        samples *= np.minimum(1, positions / max(1, count - 1))[:, None]
                if not np.isfinite(samples).all() or np.max(np.abs(samples)) >= 1:
                    raise ValueError(f"El nivel de {source.name} supera el margen de la pista.")
                stem.write(np.ascontiguousarray(np.broadcast_to(samples, (len(samples), 2))))
        ref = f"r{lane+1}"
        ET.SubElement(resources, "asset", id=ref, name=path.stem, start="0s", duration=duration,
                      hasAudio="1", audioSources="1", audioChannels="2", audioRate=str(rate),
                      src=(destination / "Logic" / path.name).as_uri())
        ET.SubElement(gap, "audio", ref=ref, lane=str(-lane), name=path.stem,
                      start="0s", offset="0s", duration=duration, role=path.stem)
    ET.indent(root)
    report["logic_xml"] = "Logic/Composicion.fcpxml"
    with (work / report["logic_xml"]).open("xb") as file:
        file.write(b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n')
        file.write(ET.tostring(root, encoding="utf-8"))
