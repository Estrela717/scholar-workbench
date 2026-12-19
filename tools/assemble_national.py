"""Edit a real Playwright capture to the exact Mandarin narration and export MP4.

Recording timecodes live outside the visible area. The only editing operations
are cropping, removing waits, adjusting playback pace, adding context and
timed captions. The program never synthesizes interactions or model output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "artifacts/national/film"
RAW = BASE / "raw"
AUDIO = BASE / "audio"
EDIT = BASE / "edit"
VERIFY = BASE / "checks"
for d in (EDIT, VERIFY):
    d.mkdir(parents=True, exist_ok=True)
FFMPEG = os.environ.get("FFMPEG_EXE") or shutil.which("ffmpeg")
FPS = 25
RATE = 48000
CONFIG = json.loads((ROOT / "media/narration.json").read_text(encoding="utf8"))
SCENES = CONFIG["scenes"]


def run(*args, stdout=False):
    if not FFMPEG:
        raise SystemExit("Set FFMPEG_EXE to an FFmpeg build with libass and H.264 support.")
    result = subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *map(str, args)],
        cwd=BASE,
        stdout=subprocess.PIPE if stdout else None,
        check=True,
    )
    return result.stdout


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalize(text):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", unicodedata.normalize("NFKC", text).lower())


def markers(scene):
    key = scene["key"]
    meta = read(RAW / (key + ".json"))
    assert len(meta["log"]) == len(scene["lines"]) and not meta["errors"]
    clip = RAW / meta["recording"]
    cache = EDIT / (key + ".markers.json")
    digest = sha(clip)
    if cache.exists() and read(cache)["sha256"] == digest:
        return clip, read(cache)["frames"]
    raw = run(
        "-threads",
        "3",
        "-i",
        clip,
        "-an",
        "-vf",
        "crop=28:10:8:942,format=rgb24",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "-",
        stdout=True,
    )
    rgb = np.frombuffer(raw, dtype=np.uint8).reshape((-1, 28 * 10, 3)).mean(axis=1)
    cuts = []
    for i in range(len(scene["lines"])):
        distance = np.max(abs(rgb - np.array([28 + i * 38, 252, 12])), axis=1)
        if key == "versions":
            # Native modal dialog backdrops also tint the bottom overscan.
            overlay = np.max(abs(rgb - np.array([20 + 20.4 * i, 155, 34])), axis=1)
            distance = np.minimum(distance, overlay * 2.5)
        marked = np.flatnonzero(distance < 16)
        if len(marked) < 5:
            raise ValueError(f"Missing visual markers in {key}, beat {i}")
        cuts.append(int(marked[0]))
    end = np.flatnonzero(np.max(abs(rgb - np.array([245, 5, 209])), axis=1) < 25)
    cuts.append(int(end[0]) if len(end) else len(rgb))
    assert min(np.diff(cuts)) >= 10, cuts
    ideal = np.array([e["wall"] for e in meta["log"]])
    drift = np.diff(np.array(cuts[:-1]) / FPS) - np.diff(ideal)
    assert max(abs(drift)) < 1.1, (key, drift)
    write(cache, {"sha256": digest, "frames": cuts, "n": len(rgb), "drift": drift.round(3).tolist()})
    return clip, cuts


def caption_segments(spoken, display):
    # Keep Latin model names together, allow a single subtitle line to occupy at most 30 em.
    width = sum(1 if ord(ch) > 255 else 0.56 for ch in display)
    if width < 30:
        return [(0, display)]
    marks = "。；、，！？"
    pairs = [(i, j) for i, v in enumerate(display) if v in marks for j, w in enumerate(spoken) if w == v]
    pairs = [(i, j) for i, j in pairs if min(i, len(display) - i - 1) >= 6]
    if not pairs:
        return [(0, display)]
    i, j = min(
        pairs,
        key=lambda a: (
            abs((a[0] + 1) / len(display) - 0.5)
            + abs((a[0] + 1) / len(display) - (a[1] + 1) / len(spoken)) * 1.5
        ),
    )
    return [(0, display[: i + 1]), (len(normalize(spoken[: j + 1])), display[i + 1 :].strip())]


def schedule(scene):
    key = scene["key"]
    meta = read(AUDIO / (key + ".json"))
    assert meta["audio_hash"] == sha(AUDIO / (key + ".mp3"))
    assert meta["voice"] == CONFIG["voice"]
    timing = []
    transcript = ""
    for offset, duration, word in meta["words"]:
        token = normalize(word)
        transcript += token
        timing.extend([offset + duration * i / len(token) for i in range(len(token))])
    spoken = [line[0] if isinstance(line, list) else line for line in scene["lines"]]
    assert normalize("".join(spoken)) == transcript, "Word alignment error: " + key
    # Preserve the natural trailing breath of each utterance.
    silence = {"intro": 0.52, "outro": 0.28}.get(key, 0.16)
    frames = math.ceil((meta["seconds"] + silence + (0.78 if key == "outro" else 0.12)) * FPS)
    ptr = 0
    starts = []
    subs = []
    for s, item in zip(spoken, scene["lines"], strict=True):
        starts.append(max(0, round((timing[ptr] + silence - 0.13) * FPS)))
        display = item[1] if isinstance(item, list) else item
        for off, text in caption_segments(s, display):
            t = max(0.045, timing[ptr + off] + silence - 0.10)
            subs.append([round(t, 2), text])
        ptr += len(normalize(s))
    starts[0] = 0
    starts.append(frames)
    assert all(0.82 < b[0] - a[0] for a, b in zip(subs, subs[1:])), (key, subs)
    return dict(
        key=key,
        title=scene["title"],
        starts=starts,
        frames=frames,
        seconds=frames / FPS,
        silence=silence,
        subtitles=[
            [t, (subs[i + 1][0] if i + 1 < len(subs) else round(silence + meta["seconds"] - 0.12, 2)), s]
            for i, (t, s) in enumerate(subs)
        ],
    )


def stamp(t, srt=False):
    ms = round(t * (1000 if srt else 100))
    s, r = divmod(ms, 1000 if srt else 100)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{r:03d}" if srt else f"{h}:{m:02d}:{s:02d}.{r:02d}"


ASS_HEADER = r"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Title,Microsoft YaHei,29,&H00F6F9F7,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,0,0,4,0,0,0,1
Style: Index,Microsoft YaHei,26,&H00BEDE85,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0.5,0,1,0,0,4,0,0,0,1
Style: Right,Microsoft YaHei,24,&H00DBDCC6,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0.5,0,1,0,0,6,0,0,0,1
Style: Speech,Microsoft YaHei,46,&H00F8FDFF,&H00FFFFFF,&H00201A0E,&H00000000,0,0,0,0,100,100,0.5,0,1,0,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def subtitle_file(plan, number):
    body = [ASS_HEADER]

    def event(style, xy, text, a=0, b=plan["seconds"]):
        assert not re.search(r"[{}\\]", text)
        body.append(f"Dialogue: 0,{stamp(a)},{stamp(b)},{style},,0,0,0,,{{\\pos({xy})}}{text}\n")

    card = plan["key"] in {"intro", "models", "outro"}
    event("Index", "43,26", f"{number:02d} / {len(SCENES):02d}")
    event("Title", "163,26", plan["title"])
    event(
        "Right",
        "1875,26",
        "AI 大模型创新应用挑战赛   ·   个人赛" if card else "知研    /    本机操作实录   ·   等待过程有剪辑",
    )
    for t, end, s in plan["subtitles"]:
        event("Speech", "960,1034", s, t, end)
    file = EDIT / (plan["key"] + ".ass")
    file.write_text("".join(body), encoding="utf-8-sig")
    return file.relative_to(BASE).as_posix()


# A small number of static detail shots magnify real text. x,y are top-left
# offsets in the original 1920x938 visible page, followed by the crop width.
DETAIL = {
    "science": {1: (265, 95, 1390), 2: (258, 98, 1648), 3: (258, 98, 1648)},
    "uncertainty": {0: (272, 114, 1610), 1: (272, 114, 1610), 2: (272, 114, 1610)},
    "sensitivity": {0: (275, 152, 1600), 1: (275, 152, 1600), 2: (275, 152, 1600), 3: (275, 152, 1600)},
    "versions": {1: (280, 80, 1360), 2: (280, 258, 1360)},
    "math": {1: (440, 175, 1470), 2: (1076, 392, 840), 3: (1076, 392, 840), 4: (435, 200, 1470)},
    "agent": {1: (266, 126, 1280), 3: (271, 29, 1560)},
    "answer": {0: (264, 105, 1640), 1: (264, 105, 1640), 3: (264, 115, 1640)},
    "matrix": {0: (257, 112, 1660), 1: (257, 112, 1660), 3: (260, 0, 1650), 4: (260, 0, 1650)},
    "vision": {1: (270, 0, 1580)},
    "network": {2: (267, 32, 1640), 3: (267, 32, 1640)},
    "frontier": {1: (638, 100, 1278), 2: (638, 100, 1278)},
    "table": {1: (196, 90, 1520), 2: (196, 183, 1520)},
    "writing": {1: (268, 96, 1630), 2: (268, 96, 1630), 4: (268, 96, 1630)},
    "clips": {
        0: (266, 110, 1640),
        1: (160, 85, 1600),
        2: (160, 85, 1600),
        3: (268, 96, 1630),
        4: (551, 140, 1340),
    },
}
# Duration in frames to keep before and after the longest pure loading intervals.
# No result is revealed until after the corresponding click.
TRIM = {"clips": {3: (65, 76)}, "writing": {1: (35, 45), 3: (33, 85), 4: (35, 44)}, "science": {2: (44, 63)}}


def encode(scene, number, plan, force=False):
    clip, cuts = markers(scene)
    key = scene["key"]
    target = EDIT / (key + ".mp4")
    ticket = EDIT / (key + ".job.json")
    sub = subtitle_file(plan, number)
    params = dict(
        clip=sha(clip),
        text=sha(BASE / sub),
        detail=DETAIL.get(key, {}),
        frames=plan["frames"],
        starts=plan["starts"],
        trim=TRIM.get(key, {}),
        encoder="tv709-h264-v2",
    )
    if not force and target.exists() and ticket.exists() and read(ticket) == json.loads(json.dumps(params)):
        print(key, "already encoded", flush=True)
        return target
    n = len(scene["lines"])
    print("Encoding", key, plan["seconds"], "s", flush=True)
    parts = ["[0:v]crop=1920:938:0:0,setsar=1,split=" + str(n) + "".join(f"[f{i}]" for i in range(n))]
    for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
        frames = plan["starts"][i + 1] - plan["starts"][i]
        # The real duplicate-version warning is visible during background
        # indexing. Keep the final confirmation instead of 30+ idle seconds.
        if key == "versions" and i == 3:
            a = max(a, b - 138)
        b -= 1
        w = 1920
        crop = ""
        if i in DETAIL.get(key, {}):
            x, y, w = DETAIL[key][i]
            h = round(w * 938 / 1920 / 2) * 2
            assert x + w <= 1920 and y + h <= 938, (key, i, x, y, w, h)
            crop = f"crop={w}:{h}:{x}:{y},"
        length = b - a
        keep = TRIM.get(key, {}).get(i)
        select = ""
        if keep and sum(keep) < length:
            lead, tail = keep
            select = f"select='lt(n,{lead})+gte(n,{length - tail})',"
            length = lead + tail
        factor = min(frames / max(1, length), 1.45)
        # For static pauses, hold an actual final frame rather than
        # unnaturally slowing the mouse cursor.
        chain = (
            f"[f{i}]trim=start_frame={a}:end_frame={b},{select}settb=AVTB,"
            f"setpts=N*{factor:.9f}/({FPS}*TB),fps={FPS}:round=near,"
            f"{crop}scale=1920:938:in_range=full:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709:flags=lanczos,"
            f"setsar=1,format=yuv420p,tpad=stop_mode=clone:stop_duration=15,"
            f"trim=end_frame={frames},setpts=N/({FPS}*TB)[c{i}]"
        )
        parts.append(chain)
    joined = "".join(f"[c{i}]" for i in range(n))
    parts.append(
        f"{joined}concat=n={n}:v=1:a=0,fps={FPS},pad=1920:1080:0:52:color=0x102c36,"
        f"drawbox=x=0:y=990:w={round(1920 * number / len(SCENES))}:h=3:color=0x72d2ad:t=fill,"
        f"ass={sub},format=yuv420p[out]"
    )
    tmp = target.with_suffix(".part.mp4")
    run(
        "-threads",
        "3",
        "-i",
        clip,
        "-filter_complex_threads",
        "3",
        "-filter_complex",
        ";".join(parts),
        "-map",
        "[out]",
        "-an",
        "-frames:v",
        plan["frames"],
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "15",
        "-threads",
        "6",
        "-pix_fmt",
        "yuv420p",
        "-video_track_timescale",
        "25000",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_range",
        "tv",
        "-g",
        "50",
        "-r",
        FPS,
        tmp,
    )
    # Count actual decoded frames. Even one missing frame would shift the narration.
    count = run(
        "-threads",
        "3",
        "-i",
        tmp,
        "-map",
        "0:v:0",
        "-vf",
        "scale=1:1,format=gray",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "-",
        stdout=True,
    )
    if len(count) != plan["frames"]:
        raise ValueError((key, len(count), plan["frames"]))
    tmp.replace(target)
    write(ticket, params)
    return target


def extract(plan):
    key = plan["key"]
    for i, (a, b) in enumerate(zip(plan["starts"], plan["starts"][1:])):
        f = round(a + 0.76 * (b - a))
        output = VERIFY / f"{key}-{i}.png"
        run(
            "-ss",
            f / FPS,
            "-threads",
            "2",
            "-i",
            EDIT / (key + ".mp4"),
            "-frames:v",
            1,
            "-threads",
            "2",
            output,
        )


def join(plans):
    # Decode to a single PCM track so individually encoded AAC priming samples
    # cannot accumulate between chapters.
    captions = []
    chapter_lines = [
        ";FFMETADATA1",
        "title=知研 · 科研文献工作台",
        "artist=曲珈莹",
        "comment=国赛个人赛，普通话合成配音，操作等待有剪辑",
    ]
    files = []
    audio = EDIT / "voice.pcm"
    cursor = 0
    with audio.open("wb") as fh:
        for plan in plans:
            key = plan["key"]
            src = AUDIO / (key + ".mp3")
            track = run("-i", src, "-ac", 1, "-ar", RATE, "-f", "s16le", "-", stdout=True)
            add = round(RATE * plan["silence"]) * 2
            pad = (RATE // FPS) * plan["frames"] * 2 - len(track) - add
            assert pad >= 0
            fh.write(bytes(add))
            fh.write(track)
            fh.write(bytes(pad))
            for a, b, text in plan["subtitles"]:
                captions.append(
                    f"{len(captions) + 1}\n{stamp(cursor / FPS + a, True)} --> {stamp(cursor / FPS + b, True)}\n{text}\n"
                )
            files.append("file '" + key + ".mp4'")
            plan["start"] = cursor / FPS
            chapter_lines.extend(
                [
                    "[CHAPTER]",
                    f"TIMEBASE=1/{FPS}",
                    f"START={cursor}",
                    f"END={cursor + plan['frames']}",
                    f"title={plan['title']}",
                ]
            )
            cursor += plan["frames"]
    assert 5 * 60 * FPS <= cursor <= 8 * 60 * FPS
    write(BASE / "timeline.json", dict(fps=FPS, frames=cursor, duration=cursor / FPS, chapters=plans))
    (BASE / "national.srt").write_text("\n".join(captions), encoding="utf-8-sig")
    (EDIT / "chapters.ffmeta").write_text("\n".join(chapter_lines) + "\n", encoding="utf-8")
    (EDIT / "files.txt").write_text("\n".join(files) + "\n", encoding="utf-8")
    dst = BASE / "national.mp4"
    tmp = dst.with_suffix(".part.mp4")
    run(
        "-f",
        "concat",
        "-safe",
        "1",
        "-i",
        EDIT / "files.txt",
        "-f",
        "s16le",
        "-ar",
        RATE,
        "-ac",
        1,
        "-i",
        audio,
        "-f",
        "ffmetadata",
        "-i",
        EDIT / "chapters.ffmeta",
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-map_metadata",
        "2",
        "-map_chapters",
        "2",
        "-c:v",
        "copy",
        "-video_track_timescale",
        "25000",
        "-af",
        "highpass=f=55,loudnorm=I=-17:TP=-1.8:LRA=8,aresample=48000",
        "-ar",
        RATE,
        "-c:a",
        "aac",
        "-b:a",
        "144k",
        "-metadata:s:a:0",
        "language=zho",
        "-movflags",
        "+faststart",
        tmp,
    )
    tmp.replace(dst)
    print(dst, round(dst.stat().st_size / 1e6, 2), "MB", cursor / FPS, "seconds", len(captions), "subtitles")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("keys", nargs="*")
    cli.add_argument("--force", action="store_true")
    cli.add_argument("--check", action="store_true", help="Save one still of each beat for inspection")
    cli.add_argument("--join", action="store_true", help="Assemble existing chapters without recoding")
    args = cli.parse_args()
    plans = []
    if set(args.keys) - {s["key"] for s in SCENES}:
        raise SystemExit("Unknown scene selection")
    for i, scene in enumerate(SCENES, 1):
        if args.keys and scene["key"] not in args.keys:
            continue
        plan = schedule(scene)
        if not args.join:
            encode(scene, i, plan, args.force)
        if args.check:
            extract(plan)
        plans.append(plan)
    if not args.keys:
        join(plans)


if __name__ == "__main__":
    main()
