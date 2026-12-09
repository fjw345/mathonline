"""Apply the reproducible post-build edits to the English exam manifest.

``build.py`` writes a raw manifest from the OCR/audio pipeline.  A few manual
decisions are applied afterwards and must survive a rebuild:

* drop sections whose source PDF is unusable (for example a truncated
  reading passage);
* attach ASR transcripts for recordings whose official transcript is missing,
  with a clear note that the original text was not found;
* copy the same transcripts to a third set that reuses the second set audio.

The edits are described in ``data/english/postprocess.json`` and are
idempotent: running this script twice produces the same manifest.

Usage:
  python -X utf8 scripts/apply_english_postprocess.py --dry-run
  python -X utf8 scripts/apply_english_postprocess.py
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.exam_models import ExamManifest  # noqa: E402

MANIFEST = ROOT / "data" / "english-exams-manifest.json"
CONFIG = ROOT / "data" / "english" / "postprocess.json"
REPORTS = ROOT / "data" / "english" / "reports"
NOTE_PREFIXES = (
    "未找到原文。以下是 TTS 模型识别的结果：",
    "找到原文。以下是 TTS 模型识别的结果：",
)


def _raw_transcript(text: str) -> str:
    text = (text or "").strip()
    for prefix in NOTE_PREFIXES:
        if text.startswith(prefix):
            return text[len(prefix) :].lstrip()
    return text


def _apply_transcripts(manifest, config, root, changes):
    asr_path = root / config["asr_transcripts"]
    if not asr_path.is_file():
        raise FileNotFoundError(f"ASR 转写文件不存在：{asr_path}")
    asr = json.loads(asr_path.read_text(encoding="utf-8"))
    note = config.get(
        "asr_note", "未找到原文。以下是 TTS 模型识别的结果：\n\n"
    )
    papers = {paper["id"]: paper for paper in manifest["papers"]}

    for paper_id, sections in asr.items():
        paper = papers.get(paper_id)
        if not paper:
            continue
        for section in paper["sections"]:
            raw = sections.get(section["id"])
            if not raw:
                continue
            text = note + _raw_transcript(raw)
            if section["transcript"] != text:
                section["transcript"] = text
                changes["transcripts"] += 1

    for target_id, source_id in (config.get("copy_listening_transcripts") or {}).items():
        target = papers.get(target_id)
        source = papers.get(source_id)
        if not target or not source:
            continue
        source_text = {
            section["id"].rsplit("-", 1)[-1]: section["transcript"]
            for section in source["sections"]
            if section["kind"].startswith("listening_") and section["transcript"]
        }
        for section in target["sections"]:
            if not section["kind"].startswith("listening_"):
                continue
            suffix = section["id"].rsplit("-", 1)[-1]
            text = source_text.get(suffix)
            if text and section["transcript"] != text:
                section["transcript"] = text
                changes["copied"] += 1


def _apply_drops(manifest, config, changes):
    drop_sections = config.get("drop_sections") or {}
    papers = {paper["id"]: paper for paper in manifest["papers"]}
    for paper_id, paper in papers.items():
        removed = []
        kept = []
        for section in paper["sections"]:
            if section["id"] in drop_sections:
                removed.append(section["id"])
            else:
                kept.append(section)
        if not removed:
            continue
        paper["sections"] = kept
        changes["dropped"].extend(removed)
        report_path = REPORTS / (paper_id + ".json")
        if report_path.is_file():
            report = json.loads(report_path.read_text(encoding="utf-8"))
            sections = report.get("sections") or {}
            for section_id in removed:
                sections.pop(section_id, None)
            report["sections"] = sections
            dropped = report.get("dropped") or []
            for section_id in removed:
                if section_id not in dropped:
                    dropped.append(section_id)
            report["dropped"] = dropped
            reasons = {
                section_id: drop_sections[section_id] for section_id in removed
            }
            report["drop_reason"] = "；".join(dict.fromkeys(reasons.values()))
            report_path.write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )


def apply_postprocess(manifest, config, root=ROOT):
    """Mutate ``manifest`` in place and return a summary of changes."""
    changes = {"transcripts": 0, "copied": 0, "dropped": []}
    _apply_transcripts(manifest, config, root, changes)
    _apply_drops(manifest, config, changes)
    manifest["papers"].sort(
        key=lambda paper: (paper["exam_date"], paper["level"], paper["paper_no"]),
        reverse=True,
    )
    manifest["generated_at"] = datetime.now(UTC).isoformat()
    ExamManifest.model_validate(manifest)
    return changes


def main():
    parser = argparse.ArgumentParser(description="应用英语题库后处理")
    parser.add_argument("--manifest", default=str(MANIFEST))
    parser.add_argument("--config", default=str(CONFIG))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    config_path = Path(args.config)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    config = json.loads(config_path.read_text(encoding="utf-8"))
    changes = apply_postprocess(manifest, config)
    summary = {
        "papers": len(manifest["papers"]),
        "sections": sum(len(paper["sections"]) for paper in manifest["papers"]),
        "questions": sum(
            len(section["questions"])
            for paper in manifest["papers"]
            for section in paper["sections"]
        ),
        **changes,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.dry_run:
        print("dry run: manifest not written")
        return 0
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"wrote {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
