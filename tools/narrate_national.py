"""Render only the reviewed national-demo text with a generic Mandarin neural voice.

Do not invoke without permission to send the script to Microsoft's voice service.
No source PDFs, screenshots, model logs, or credentials are transmitted. Reuses
completed clips, keyed by script, voice settings and boundary format.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import os
import shutil
import subprocess
from pathlib import Path

import edge_tts

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "artifacts" / "national" / "film"
AUDIO = BASE / "audio"
SCRIPT = ROOT / "media" / "narration.json"
FFMPEG = os.environ.get("FFMPEG_EXE") or shutil.which("ffmpeg")


def content(scene):
    return "".join(x[0] if isinstance(x, list) else x for x in scene["lines"])


def signature(voice, rate, scene):
    value = json.dumps([voice, rate, content(scene), "word-v1"], ensure_ascii=False)
    return hashlib.sha256(value.encode()).hexdigest()


def duration(path):
    pcm = subprocess.check_output(
        [FFMPEG, "-v", "error", "-i", str(path), "-ac", "1", "-ar", "24000", "-f", "s16le", "-"]
    )
    return len(pcm) / 48000


async def speak(voice, rate, scene):
    key = scene["key"]
    text = content(scene)
    path = AUDIO / (key + ".mp3")
    meta = AUDIO / (key + ".json")
    digest = signature(voice, rate, scene)
    if path.is_file() and meta.is_file():
        item = json.loads(meta.read_text(encoding="utf8"))
        if (
            item.get("signature") == digest
            and item.get("audio_hash") == hashlib.sha256(path.read_bytes()).hexdigest()
        ):
            return item
    print("Synthesizing", key, flush=True)
    for attempt in range(4):
        try:
            parts = bytearray()
            words = []
            narration = edge_tts.Communicate(
                text,
                voice,
                rate=rate,
                boundary="WordBoundary",
                connect_timeout=18,
                receive_timeout=60,
                proxy=os.environ.get("TTS_PROXY"),
            )
            async for frame in narration.stream():
                if frame["type"] == "audio":
                    parts.extend(frame["data"])
                elif frame["type"] in ("WordBoundary", "SentenceBoundary"):
                    words.append(
                        [
                            round(frame["offset"] / 1e7, 3),
                            round(frame["duration"] / 1e7, 3),
                            html.unescape(frame["text"]),
                        ]
                    )
            if not parts:
                raise RuntimeError("No audio")
            working = path.with_suffix(".part.mp3")
            working.write_bytes(parts)
            seconds = duration(working)
            if seconds < max(1, len(text) / 10) or seconds > len(text) * 1.4:
                raise RuntimeError(f"Unexpected duration: {seconds}")
            working.replace(path)
            info = {
                "key": key,
                "seconds": round(seconds, 3),
                "signature": digest,
                "audio_hash": hashlib.sha256(parts).hexdigest(),
                "voice": voice,
                "rate": rate,
                "words": words,
            }
            meta.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf8")
            return info
        except Exception as exc:
            print(key, type(exc).__name__, flush=True)
            if attempt == 3:
                raise
            await asyncio.sleep(3 * (attempt + 1))


async def main(keys):
    if not FFMPEG:
        raise SystemExit("Set FFMPEG_EXE or install ffmpeg on PATH")
    data = json.loads(SCRIPT.read_text(encoding="utf8"))
    AUDIO.mkdir(exist_ok=True, parents=True)
    total = 0
    for scene in data["scenes"]:
        if keys and scene["key"] not in keys:
            continue
        item = await speak(data["voice"], scene.get("rate", data["rate"]), scene)
        print(item["key"], item["seconds"], len(item["words"]), flush=True)
        total += item["seconds"]
    print("Total speech", round(total, 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keys", nargs="*")
    asyncio.run(main(parser.parse_args().keys))
