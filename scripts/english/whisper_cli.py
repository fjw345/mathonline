"""WSL 侧的一次性转写工具：只用于定位听力大题边界。

用法：python whisper_cli.py <audio> <output.json> [model]
"""

import json
import subprocess
import sys
import tempfile
import wave

import numpy as np
from faster_whisper import WhisperModel


def load_audio(path):
    """Decode with ffmpeg and read PCM with the stdlib.

    This avoids faster-whisper's PyAV decoding path, which breaks with some
    newer PyAV builds shipped by Linux distributions.
    """
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
        wav_path = handle.name
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            path,
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "wav",
            wav_path,
        ],
        check=True,
    )
    with wave.open(wav_path, "rb") as source:
        frames = source.readframes(source.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def main():
    audio, output = sys.argv[1], sys.argv[2]
    model_name = sys.argv[3] if len(sys.argv) > 3 else "base.en"
    samples = load_audio(audio)
    model = WhisperModel(
        model_name, device="cpu", compute_type="int8", cpu_threads=8
    )
    segments, info = model.transcribe(
        samples,
        language="en",
        vad_filter=True,
        beam_size=1,
        condition_on_previous_text=False,
    )
    rows = [
        {
            "start": round(item.start, 3),
            "end": round(item.end, 3),
            "text": item.text.strip(),
        }
        for item in segments
    ]
    with open(output, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "duration": round(len(samples) / 16000, 3),
                "language": info.language,
                "segments": rows,
            },
            handle,
            ensure_ascii=False,
        )
    print(f"segments={len(rows)} duration={len(samples) / 16000:.1f}")


if __name__ == "__main__":
    main()
