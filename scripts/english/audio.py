"""听力音频：压缩、计时和按大题定位。"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WHISPER_CACHE = ROOT / "output" / "english-ocr"
TIMINGS_FILE = ROOT / "data" / "english" / "audio-timings.json"


def _tool(name):
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"找不到 {name}，请确认 ffmpeg 已加入 PATH。")
    return path


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def probe(path):
    output = subprocess.run(
        [
            _tool("ffprobe"),
            "-v",
            "error",
            "-show_entries",
            "format=duration,size,bit_rate",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    data = json.loads(output)["format"]
    return {
        "duration_ms": round(float(data["duration"]) * 1000),
        "size": int(data["size"]),
        "bit_rate": int(data.get("bit_rate") or 0),
    }


def encode(source, target, bitrate="80k"):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file():
        return target
    subprocess.run(
        [
            _tool("ffmpeg"),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-c:a",
            "libmp3lame",
            "-b:a",
            bitrate,
            str(target),
        ],
        check=True,
    )
    return target


def transcribe(audio):
    """Run Whisper in WSL once per audio content and cache the segments."""
    audio = Path(audio)
    digest = sha256(audio)
    WHISPER_CACHE.mkdir(parents=True, exist_ok=True)
    cache = WHISPER_CACHE / f"whisper-{digest}.json"
    if cache.is_file():
        return json.loads(cache.read_text(encoding="utf-8"))
    from .mineru import wsl_path

    command = (
        "export HOME=/home/aaa; cd /mnt/e/GitRepo/mathonline; "
        "/home/aaa/venvs/whisper/bin/python -X utf8 "
        "scripts/english/whisper_cli.py "
        f"'{wsl_path(audio)}' '{wsl_path(cache)}' base.en"
    )
    result = subprocess.run(
        ["wsl", "bash", "-lc", command],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=3600,
    )
    if result.returncode != 0 or not cache.is_file():
        raise RuntimeError(
            "Whisper 转写失败：%s\n%s" % (audio.name, result.stderr[-2000:])
        )
    return json.loads(cache.read_text(encoding="utf-8"))


def detect_timings(audio, overrides=None):
    """Return {duration_ms, b_ms, c_ms} for Section A/B/C boundaries."""
    digest = sha256(audio)
    overrides = dict(overrides or {})
    if TIMINGS_FILE.is_file():
        data = json.loads(TIMINGS_FILE.read_text(encoding="utf-8"))
        overrides = data.get(digest) or data.get(Path(audio).name) or overrides
    duration = probe(audio)["duration_ms"]
    b = overrides.get("b_ms")
    c = overrides.get("c_ms")
    if b is None or c is None:
        metadata = transcribe(audio)
        segments = metadata["segments"]
        duration = round(metadata["duration"] * 1000)

        def first(pattern):
            regex = re.compile(pattern, re.I)
            for segment in segments:
                if regex.search(segment["text"]):
                    return segment["start"]
            return None

        if b is None:
            found = (
                first(r"\bSection\s+B\b")
                or first(r"\bB\b[.,:]?\s*Directions?\b")
                or first(r"\btwo\s+(?:long\s+)?conversations?\b")
            )
            if found is None:
                raise RuntimeError(
                    "无法定位听力 Section B，请补充 audio-timings.json"
                )
            b = round(found * 1000) - 300
        if c is None:
            found = (
                first(r"\bSection\s+C\b")
                or first(r"\bC\b[.,:]?\s*Directions?\b")
                or first(r"\bthree\s+(?:recordings?|passages?|lectures?)\b")
            )
            if found is None:
                raise RuntimeError(
                    "无法定位听力 Section C，请补充 audio-timings.json"
                )
            c = round(found * 1000) - 300
    duration_ms = int(duration)
    b = max(60_000, int(b))
    c = max(b + 60_000, int(c))
    if c >= duration_ms - 30_000:
        raise RuntimeError("听力 Section C 边界越界，请检查音频或补充人工计时")
    return {"duration_ms": duration_ms, "b_ms": b, "c_ms": c}
