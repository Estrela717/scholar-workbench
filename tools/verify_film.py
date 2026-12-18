"""Validate the final MP4, captions, chapter clocks and encoded narration.

Run after assemble_national.py. Decodes the entire video and audio using a
local FFmpeg. Full resolution screenshots are inspected separately.
"""

import hashlib
import json
import re
import subprocess

import numpy as np
from assemble_national import BASE, EDIT, FFMPEG, RATE, SCENES, read


def decode(path, *options):
    r = subprocess.run(
        [FFMPEG, "-hide_banner", "-nostats", "-nostdin", "-xerror", "-threads", "4", "-i", path, *options],
        capture_output=True,
        check=True,
    )
    return r.stdout, r.stderr.decode("utf8", errors="replace").replace("\r", "")


def srt_clock(s):
    h, m, s = s.replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def verify():
    dest = BASE / "national.mp4"
    srt = (BASE / "national.srt").read_text(encoding="utf-8-sig")
    data = read(BASE / "timeline.json")
    fps = data["fps"]
    duration = data["duration"]
    assert 5 * 60 <= duration <= 8 * 60
    pts_bytes, logs = decode(
        dest,
        "-map",
        "0:v:0",
        "-vf",
        "scale=128:72,blackdetect=d=0.24:pix_th=0.05,scale=2:2,format=gray,showinfo",
        "-threads",
        "2",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "-",
    )
    lead = logs.split("Stream mapping:")[0]
    assert re.search(r"Video: h264.*1920x1080.*25 fps", lead)
    assert re.search(r"Audio: aac.*48000 Hz", lead)
    assert len(pts_bytes) == 4 * data["frames"], (len(pts_bytes) // 4, data["frames"])
    timestamps = [float(v) for v in re.findall(r"\bpts_time:([\d.]+)", logs)]
    assert len(timestamps) == data["frames"]
    video_drift = np.asarray(timestamps) - np.arange(len(timestamps)) / fps
    gaps = np.diff(timestamps)
    assert 0.03 < gaps.min() <= gaps.max() < 0.051, (gaps.min(), gaps.max())
    assert np.max(abs(video_drift)) < 0.11, video_drift[-1]
    assert "black_start:" not in logs
    chapters = [
        (float(a), float(b)) for a, b in re.findall(r"Chapter #0:\d+: start ([\d.]+), end ([\d.]+)", lead)
    ]
    assert len(chapters) == len(data["chapters"]) == len(SCENES)
    pcm, sound = decode(
        dest,
        "-map",
        "0:a:0",
        "-af",
        "silencedetect=noise=-45dB:d=1.5,ebur128=peak=true:framelog=verbose",
        "-ac",
        "1",
        "-ar",
        str(RATE),
        "-f",
        "s16le",
        "-",
    )
    loudness = float(re.findall(r"\bI:\s+(-?[\d.]+) LUFS", sound)[-1])
    peak = float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", sound)[-1])
    assert -20 < loudness < -14 and -6 < peak < -0.2, (loudness, peak)
    long = [float(v) for v in re.findall(r"silence_duration:\s*([\d.]+)", sound)]
    assert not long or max(long) < 2.4, long
    reference = np.memmap(EDIT / "voice.pcm", mode="r", dtype="<i2")
    wave = np.frombuffer(pcm, dtype="<i2")
    assert abs(len(wave) / RATE - duration) < 0.1
    sync = []
    calls = []
    for idx, (plan, (a, b)) in enumerate(zip(data["chapters"], chapters, strict=True)):
        assert SCENES[idx]["title"] == plan["title"] and plan["title"] in lead
        assert abs(a - plan["start"]) < 0.002 and abs(b - a - plan["frames"] / fps) < 0.002
        for start, stop, text in plan["subtitles"]:
            calls.append((a + start, a + stop, text))

        # Compare speech energy envelopes at 20 ms resolution; large lags,
        # shifted chapters, clipped exports or silent swaps should fail.
        def profile(raw, a=a, b=b):
            start = round(a * RATE)
            n = round((b - a) * 50)
            signal = raw[start : start + n * (RATE // 50)].astype(np.float32).reshape(n, -1)
            return np.sqrt(np.mean(signal**2, axis=1))

        first = profile(reference)
        second = profile(wave)
        corr = float(np.corrcoef(first, second)[0, 1])
        assert corr > 0.86, (plan["key"], corr)
        sync.append(round(corr, 4))
    cues = srt.strip().split("\n\n")
    prev = 0
    for i, (cue, (start, stop, text)) in enumerate(zip(cues, calls, strict=True), 1):
        number, span, contents = cue.split("\n", 2)
        a, b = map(srt_clock, span.split(" --> "))
        assert i == int(number) and 0 <= prev <= a < b <= duration and b - a >= 0.8, (i, a, b, prev)
        assert abs(start - a) <= 0.002 and abs(stop - b) <= 0.002 and text == contents
        prev = b
    result = {
        "sha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
        "bytes": dest.stat().st_size,
        "resolution": "1920x1080",
        "video": "H.264",
        "audio": "AAC 48 kHz",
        "planned_s": duration,
        "decoded_audio_s": round(len(wave) / RATE, 4),
        "decoded_frames": len(timestamps),
        "fps": fps,
        "max_abs_video_drift_ms": round(1000 * float(np.max(abs(video_drift))), 4),
        "chapters": len(chapters),
        "subtitle_count": len(cues),
        "loudness_lufs": loudness,
        "true_peak_dbfs": peak,
        "silence_over_1_5s": long,
        "minimum_chapter_audio_envelope_correlation": min(sync),
        "visual_beats": sum(len(p["starts"]) - 1 for p in data["chapters"]),
    }
    print(result)
    (BASE / "verified.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    verify()
