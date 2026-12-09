"""English exam post-processing: transcript notes and dropped sections."""

import copy
import json
from pathlib import Path

from scripts.apply_english_postprocess import (
    _apply_drops,
    _raw_transcript,
    apply_postprocess,
)

MANIFEST = Path(__file__).resolve().parents[1] / "data" / "english-exams-manifest.json"


def test_raw_transcript_strips_both_notes():
    assert _raw_transcript("找到原文。以下是 TTS 模型识别的结果：\n\nHello.") == "Hello."
    assert _raw_transcript("未找到原文。以下是 TTS 模型识别的结果：\n\nHello.") == "Hello."
    assert _raw_transcript("Hello.") == "Hello."


def test_apply_transcripts_is_idempotent():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    paper = copy.deepcopy(
        next(item for item in manifest["papers"] if item["id"] == "cet6-2026-06-p1")
    )
    manifest["papers"] = [paper]
    section = next(
        item for item in paper["sections"] if item["id"].endswith("listening-a")
    )
    section["transcript"] = ""
    config = {
        "asr_transcripts": "asr.json",
        "asr_note": "未找到原文。以下是 TTS 模型识别的结果：\n\n",
        "copy_listening_transcripts": {},
        "drop_sections": {},
    }
    root = Path(__file__).resolve().parents[1] / "tmp"
    root.mkdir(exist_ok=True)
    (root / "asr.json").write_text(
        json.dumps({paper["id"]: {section["id"]: "Hello."}}, ensure_ascii=False),
        encoding="utf-8",
    )
    try:
        first = apply_postprocess(manifest, config, root)
        assert first["transcripts"] == 1
        assert section["transcript"].startswith("未找到原文。")
        second = apply_postprocess(manifest, config, root)
        assert second["transcripts"] == 0
        assert section["transcript"].count("未找到原文") == 1
    finally:
        (root / "asr.json").unlink(missing_ok=True)


def test_apply_drops_removes_section():
    manifest = {
        "papers": [
            {
                "id": "paper-x",
                "sections": [{"id": "keep"}, {"id": "drop-me"}],
            }
        ]
    }
    changes = {"transcripts": 0, "copied": 0, "dropped": []}
    _apply_drops(manifest, {"drop_sections": {"drop-me": "测试原因"}}, changes)
    assert [section["id"] for section in manifest["papers"][0]["sections"]] == [
        "keep"
    ]
    assert changes["dropped"] == ["drop-me"]
