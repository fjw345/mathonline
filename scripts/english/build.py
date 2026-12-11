"""把 MinerU 结果合并成可导入的英语真题清单。

用法：
  python -X utf8 scripts/english/build.py --sessions 2025-12 2026-06
  python -X utf8 scripts/english/build.py --papers cet4-2025-12-p1

输出：
  data/english-exams-manifest.json
  data/english/reports/<paper>.json
  data/english/audio/<paper>.mp3
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.exam_models import ExamManifest  # noqa: E402
from scripts.english import audio, mineru  # noqa: E402
from scripts.english.answers import parse_analysis  # noqa: E402
from scripts.english.paper import parse_question_paper  # noqa: E402
from scripts.english.sources import DEFAULT_ROOT, discover  # noqa: E402

DATA = ROOT / "data" / "english"
OVERRIDES = DATA / "overrides"
REPORTS = DATA / "reports"
AUDIO_DIR = DATA / "audio"
MANIFEST = ROOT / "data" / "english-exams-manifest.json"

SECTION_SUFFIX = {
    "writing": "writing",
    "listening_news": "listening-a",
    "listening_conversation": "listening-b",
    "listening_passage": "listening-c",
    "banked_cloze": "cloze",
    "matching": "matching",
    "careful_reading": None,  # numbered by passage
    "translation": "translation",
}


class BuildError(RuntimeError):
    pass


def load_overrides(paper_id):
    path = OVERRIDES / (paper_id + ".json")
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _apply_option_overrides(sections, overrides):
    by_number = {}
    for section in sections:
        for question in section["questions"]:
            by_number[question["number"]] = question
    for number, options in (overrides.get("options") or {}).items():
        question = by_number.get(int(number))
        if not question:
            continue
        existing = {item["key"]: item["text"] for item in question["options"]}
        existing.update(options)
        question["options"] = [
            {"key": key, "text": existing[key]} for key in sorted(existing)
        ]
    for number, stem in (overrides.get("stems") or {}).items():
        question = by_number.get(int(number))
        if question:
            question["stem"] = stem


def _apply_question_overrides(sections, overrides):
    """Insert a question that OCR dropped from the paper (official text only)."""
    for number, payload in (overrides.get("questions") or {}).items():
        number = int(number)
        if any(
            question["number"] == number
            for section in sections
            for question in section["questions"]
        ):
            continue
        target = None
        for section in sections:
            numbers = [question["number"] for question in section["questions"]]
            if (
                section["kind"] == "careful_reading"
                and numbers
                and min(numbers) <= number <= max(numbers) + 1
            ):
                target = section
                break
        if target is None:
            continue
        options = [
            {"key": key, "text": text}
            for key, text in sorted((payload.get("options") or {}).items())
        ]
        target["questions"].append(
            {
                "number": number,
                "stem": payload.get("stem", ""),
                "options": options,
                "raw": "",
            }
        )
        target["questions"].sort(key=lambda question: question["number"])


def _apply_passage_overrides(sections, overrides):
    for kind, text in (overrides.get("passages") or {}).items():
        for section in sections:
            if kind.startswith(section["kind"]) or section["kind"] == kind:
                section["passage_text"] = text
    for kind, bank in (overrides.get("banks") or {}).items():
        for section in sections:
            if section["kind"] == kind:
                section["bank"] = [
                    {"key": key, "text": text} for key, text in bank.items()
                ]


def _reference_source(source):
    """Find the same-session second set used as the shared-content source."""
    from scripts.english.sources import discover

    ref_id = f"{source.level}-{source.exam_date}-p2"
    if ref_id == source.id:
        return None
    for candidate in discover(sessions=[source.exam_date])[0]:
        if candidate.id == ref_id:
            return candidate
    return None


def _reference_bundle(source, report):
    ref = _reference_source(source)
    if not ref:
        return None
    qtext = mineru.parse_pdf(ref.question_pdf)
    atext = mineru.parse_pdf(ref.analysis_pdf)
    ref_sections, _ = parse_question_paper(
        qtext, {"title": ref.title, "level": ref.level}
    )
    ref_analysis = parse_analysis(atext, {"title": ref.title})
    ref_overrides = load_overrides(ref.id)
    if ref_overrides:
        _apply_option_overrides(ref_sections, ref_overrides)
        for number, letter in (ref_overrides.get("answers") or {}).items():
            entry = ref_analysis["answers"].setdefault(int(number), {})
            entry["answer"] = letter
            entry["ambiguous"] = False
        for number, explanation in (ref_overrides.get("explanations") or {}).items():
            ref_analysis["answers"].setdefault(int(number), {})[
                "explanation"
            ] = explanation
    report["reference"] = ref.id
    return ref_sections, ref_analysis


def _merge_reference_answers(analysis, sections, ref_analysis):
    for section in sections:
        for question in section["questions"]:
            info = ref_analysis["answers"].get(question["number"])
            if info and info.get("answer"):
                analysis["answers"][question["number"]] = dict(info)


def _fill_shared_sections(source, sections, analysis, report):
    """Complete a third set that only prints its unique parts.

    Official multi-set papers share listening (and sometimes one careful
    reading passage) with the second set.  Those sections are copied from
    the second set so the paper still covers 1-55 without guessing answers.
    """
    bundle = _reference_bundle(source, report)
    if not bundle:
        return sections
    ref_sections, ref_analysis = bundle
    hearing = [
        section
        for section in sections
        if section["kind"].startswith("listening_") and section["questions"]
    ]
    if not hearing:
        ref_listening = [
            section
            for section in ref_sections
            if section["kind"].startswith("listening_")
        ]
        sections = [
            section
            for section in sections
            if not section["kind"].startswith("listening_")
        ]
        index = next(
            (i for i, section in enumerate(sections) if section["kind"] == "writing"),
            -1,
        ) + 1
        sections[index:index] = ref_listening
        _merge_reference_answers(analysis, ref_listening, ref_analysis)
        report["reuse"] = sorted(set(report.get("reuse", [])) | {"listening"})

    numbers = {
        question["number"]
        for section in sections
        if section["kind"] == "careful_reading"
        for question in section["questions"]
    }
    if 46 in numbers and 51 not in numbers:
        ref_second = [
            section
            for section in ref_sections
            if section["kind"] == "careful_reading" and section["letter"] == "C2"
        ]
        if ref_second:
            index = max(
                i
                for i, section in enumerate(sections)
                if section["kind"] == "careful_reading"
            ) + 1
            sections[index:index] = ref_second
            _merge_reference_answers(analysis, ref_second, ref_analysis)
            report["reuse"] = sorted(
                set(report.get("reuse", [])) | {"reading-2"}
            )
    elif 51 in numbers and 46 not in numbers:
        ref_first = [
            section
            for section in ref_sections
            if section["kind"] == "careful_reading" and section["letter"] == "C1"
        ]
        if ref_first:
            index = min(
                i
                for i, section in enumerate(sections)
                if section["kind"] == "careful_reading"
            )
            sections[index:index] = ref_first
            _merge_reference_answers(analysis, ref_first, ref_analysis)
            report["reuse"] = sorted(
                set(report.get("reuse", [])) | {"reading-1"}
            )
    analysis["transcripts"].update(ref_analysis.get("transcripts") or {})
    return sections


def _audio_payload(source, overrides, report):
    if not source.audio:
        raise BuildError("缺少听力音频")
    target = AUDIO_DIR / (source.id + ".mp3")
    source_audio = overrides.get("audio_source") or source.audio
    source_audio = str(source_audio).replace(
        "${ENGLISH_EXAM_ROOT}",
        os.getenv("ENGLISH_EXAM_ROOT") or str(DEFAULT_ROOT),
    )
    source_audio = Path(source_audio)
    if not source_audio.is_absolute():
        source_audio = ROOT / source_audio
    if overrides.get("audio_source") and target.is_file():
        target.unlink()
    audio.encode(source_audio, target)
    metadata = audio.probe(target)
    timing = audio.detect_timings(target, overrides.get("audio"))
    report["audio"] = {
        "file": target.name,
        "duration_ms": metadata["duration_ms"],
        "b_ms": timing["b_ms"],
        "c_ms": timing["c_ms"],
    }
    if overrides.get("audio"):
        report["audio"].update(overrides["audio"])
    if not (600_000 < metadata["duration_ms"] < 1_800_000):
        raise BuildError("听力时长异常：%s" % metadata["duration_ms"])
    digest = audio.sha256(target)
    return (
        {
            "asset_id": "exam-audio-" + source.id,
            "file": target.name,
            "content_type": "audio/mpeg",
            "size": target.stat().st_size,
            "sha256": digest,
            "duration_ms": metadata["duration_ms"],
        },
        timing,
    )


def _normalise_section(section, paper_id, questions_answers, analysis, report):
    kind = section["kind"]
    if kind not in SECTION_SUFFIX:
        raise BuildError("未知答题组类型：" + kind)
    if kind == "careful_reading":
        suffix = "reading-" + section["letter"][-1]
    elif kind.startswith("listening_"):
        suffix = "listening-" + section["letter"].lower()
    else:
        suffix = SECTION_SUFFIX[kind]
    section_id = f"{paper_id}-{suffix}"
    text = kind in ("writing", "translation")
    questions = []
    for index, question in enumerate(section["questions"], 1):
        info = questions_answers.get(question["number"], {})
        if not text:
            if not info.get("answer"):
                raise BuildError(f"第 {question['number']} 题缺少答案")
            if kind.startswith("listening_"):
                question["stem"] = question.get("stem") or info.get("stem", "")
            if kind == "careful_reading" and not question.get("stem"):
                raise BuildError(f"第 {question['number']} 题缺少题干")
            if kind in ("listening_news", "listening_conversation",
                        "listening_passage", "careful_reading"):
                if len(question.get("options") or []) != 4:
                    raise BuildError(
                        f"第 {question['number']} 题选项不是四个："
                        f"{[item['key'] for item in question.get('options', [])]}"
                    )
            correct = info["answer"]
            valid = {option["key"] for option in section.get("bank") or []} or {
                "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K",
                "L", "M", "N", "O",
            }
            if correct not in valid:
                raise BuildError(f"第 {question['number']} 题答案无效：{correct}")
        questions.append(
            {
                "id": f"{section_id}-q{question['number']}",
                "number": question["number"],
                "stem": question.get("stem", ""),
                "options": question.get("options", []),
                "answer_kind": "text" if text else "choice",
                "score": 0 if text else 1,
                "order_index": index,
                "correct_options": [] if text else [info["answer"]],
                "answer_text": "",
                "explanation": "" if text else (info.get("explanation") or ""),
            }
        )
    if text:
        reference = (
            analysis["writing"] if kind == "writing" else analysis["translation"]
        )
        if not reference.strip():
            raise BuildError(f"{kind} 缺少参考范文/译文")
        for question in questions:
            question["answer_text"] = reference
    transcript = ""
    if kind.startswith("listening_"):
        transcript = analysis["transcripts"].get(section["letter"], "")
    return {
        "id": section_id,
        "kind": kind,
        "title": section["title"],
        "subtitle": section["subtitle"],
        "instructions": section.get("instructions", ""),
        "passage_title": section.get("passage_title", ""),
        "passage_text": section.get("passage_text", ""),
        "bank": section.get("bank", []),
        "transcript": transcript,
        "audio_start_ms": None,
        "audio_end_ms": None,
        "order_index": 0,
        "questions": questions,
    }


def build_paper(source, force=False):
    report = {"paper": source.id, "warnings": [], "sections": {}, "overrides": []}
    overrides = load_overrides(source.id)
    if overrides:
        report["overrides"] = sorted(overrides)
    if not (
        mineru.is_cached(source.question_pdf)
        and mineru.is_cached(source.analysis_pdf)
    ):
        print("   restart MinerU (clean heap)", flush=True)
        mineru.restart()
    question_text = mineru.parse_pdf(source.question_pdf, force=force)
    analysis_text = mineru.parse_pdf(source.analysis_pdf, force=force)
    sections, parser_report = parse_question_paper(
        question_text, {"title": source.title, "level": source.level}
    )
    analysis = parse_analysis(analysis_text, {"title": source.title})
    report["parser"] = parser_report
    if source.paper_no == 3:
        sections = _fill_shared_sections(source, sections, analysis, report)
    _apply_option_overrides(sections, overrides)
    _apply_question_overrides(sections, overrides)
    _apply_passage_overrides(sections, overrides)
    if overrides.get("writing"):
        analysis["writing"] = overrides["writing"]
    if overrides.get("translation"):
        analysis["translation"] = overrides["translation"]

    audio_payload, timing = _audio_payload(source, overrides, report)
    audio_payload["asset_id"] = "exam-audio-" + source.id

    answers = {
        number: dict(info) for number, info in analysis["answers"].items()
    }
    for number, letter in (overrides.get("answers") or {}).items():
        answers.setdefault(int(number), {})["answer"] = letter
        answers[int(number)]["ambiguous"] = False
    for number, explanation in (overrides.get("explanations") or {}).items():
        answers.setdefault(int(number), {})["explanation"] = explanation

    missing = [
        number for number in range(1, 56) if not answers.get(number, {}).get("answer")
    ]
    ambiguous = [
        number
        for number, info in answers.items()
        if info.get("ambiguous") and info.get("answer")
    ]
    report["warnings"] = (["未识别答案：" + ",".join(map(str, missing))] if missing else []) + (
        ["答案需复核：" + ",".join(map(str, sorted(ambiguous)))] if ambiguous else []
    )

    built = []
    for order, section in enumerate(sections, 1):
        built_section = _normalise_section(
            section, source.id, answers, analysis, report
        )
        built_section["order_index"] = order
        built.append(built_section)
    listening = [item for item in built if item["kind"].startswith("listening_")]
    for item, letter in zip(listening, "ABC"):
        if letter == "A":
            item["audio_start_ms"] = 0
            item["audio_end_ms"] = timing["b_ms"]
        elif letter == "B":
            item["audio_start_ms"] = timing["b_ms"]
            item["audio_end_ms"] = timing["c_ms"]
        else:
            item["audio_start_ms"] = timing["c_ms"]
            item["audio_end_ms"] = audio_payload["duration_ms"]

    # Hard checks: one paper has 25 listening, 10 cloze, 10 matching, 10 reading.
    objectives = []
    for item in built:
        if item["kind"] == "banked_cloze":
            expected = list(range(26, 36))
        elif item["kind"] == "matching":
            expected = list(range(36, 46))
        elif item["kind"] == "careful_reading":
            expected = (
                list(range(46, 51)) if item["id"].endswith("-reading-1") else list(range(51, 56))
            )
        elif item["kind"].startswith("listening_"):
            expected = None
        else:
            expected = None
        if expected:
            got = [q["number"] for q in item["questions"]]
            if got != expected:
                raise BuildError(f"{item['id']} 题号不完整：{got}")
            objectives.extend(got)
    listening_numbers = sorted(
        q["number"] for item in listening for q in item["questions"]
    )
    if listening_numbers != list(range(1, 26)):
        raise BuildError(f"听力题号不完整：{listening_numbers}")
    objectives.extend(listening_numbers)
    if sorted(objectives) != list(range(1, 56)):
        raise BuildError("客观题题号不是 1-55")
    for item in built:
        report["sections"][item["id"]] = {
            "kind": item["kind"],
            "questions": len(item["questions"]),
        }

    paper = {
        "id": source.id,
        "level": source.level,
        "exam_date": source.exam_date,
        "paper_no": source.paper_no,
        "title": source.title,
        "source_note": source.source_note
        + (f"；{source.audio_note}" if source.audio_note else ""),
        "status": "published",
        "audio": audio_payload,
        "sections": built,
    }
    return paper, report


def main():
    parser = argparse.ArgumentParser(description="生成英语四六级真题清单")
    parser.add_argument("--sessions", nargs="*", default=[])
    parser.add_argument("--papers", nargs="*", default=[])
    parser.add_argument("--root", default="")
    parser.add_argument("--force", action="store_true", help="忽略 OCR 缓存")
    parser.add_argument("--keep-going", action="store_true", help="单套失败后继续")
    args = parser.parse_args()

    sources, skipped = discover(args.root or None, sessions=args.sessions)
    if args.papers:
        wanted = set(args.papers)
        sources = [source for source in sources if source.id in wanted]
    REPORTS.mkdir(parents=True, exist_ok=True)
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    papers = []
    failures = []
    for source in sources:
        print(f"== {source.id} {source.title}", flush=True)
        try:
            paper, report = build_paper(source, force=args.force)
        except Exception as exc:
            failures.append((source.id, str(exc)))
            print(f"   FAIL: {exc}", flush=True)
            (REPORTS / (source.id + ".json")).write_text(
                json.dumps(
                    {"paper": source.id, "error": str(exc)},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            if not args.keep_going:
                raise
            continue
        papers.append(paper)
        (REPORTS / (source.id + ".json")).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            f"   ok sections={len(paper['sections'])} "
            f"warnings={len(report['warnings'])}",
            flush=True,
        )
    manifest = {
        "schema_version": 1,
        "kind": "english-exams",
        "generated_at": datetime.now(UTC).isoformat(),
        "papers": papers,
    }
    ExamManifest.model_validate(manifest)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"wrote {MANIFEST.relative_to(ROOT)} papers={len(papers)} "
        f"failures={len(failures)} skipped={len(skipped)}"
    )
    if skipped:
        for item in skipped:
            print("skip:", item)
    if failures:
        print("failures:", failures)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
