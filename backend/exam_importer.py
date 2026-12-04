"""英语四六级真题清单导入。

只做新增/更新，不删除清单之外的卷、组、题或用户作答记录。音频按内容哈希
存放：同一段音频重复导入不会重写对象；音频内容变化会产生新对象和新资产，
旧卷仍可继续播放旧版本，避免缓存或历史链接指向被覆盖的文件。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from . import config
from .auth import now
from .exam_models import ExamManifest
from .store import store

AUDIO_PURPOSE = "exam_audio"


def _read_audio(audio, audio_dir):
    source = (Path(audio_dir) / audio.file).resolve()
    if not source.is_file():
        raise ValueError(f"音频文件缺失：{audio.file}")
    raw = source.read_bytes()
    if len(raw) != audio.size:
        raise ValueError(f"音频大小与清单不一致：{audio.file}")
    if hashlib.sha256(raw).hexdigest() != audio.sha256:
        raise ValueError(f"音频校验失败：{audio.file}")
    return raw


def _audio_path(audio):
    suffix = Path(audio.file).suffix.lower() or ".mp3"
    return f"exam/audio/{audio.sha256[:24]}{suffix}"


def _upload_audio(audio, audio_dir, repository):
    raw = _read_audio(audio, audio_dir)
    path = _audio_path(audio)
    object_path = config.ROOT / "data" / "assets" / path
    if config.MODE == "local":
        object_path.parent.mkdir(parents=True, exist_ok=True)
        if not object_path.exists() or object_path.stat().st_size != len(raw):
            object_path.write_bytes(raw)
    else:
        repository.request(
            "POST",
            f"/storage/v1/object/{config.BUCKET}/{path}",
            headers={"Content-Type": audio.content_type, "x-upsert": "true"},
            content=raw,
        )
    asset = {
        "id": audio.asset_id,
        "owner_id": None,
        "purpose": AUDIO_PURPOSE,
        "path": path,
        "content_type": audio.content_type,
        "width": 0,
        "height": 0,
        "problem_id": None,
        "source_path": "",
        "created_at": now(),
    }
    existing = repository.get("media_assets", id=audio.asset_id)
    if existing and all(existing.get(k) == v for k, v in asset.items() if k != "created_at"):
        return False
    repository.put("media_assets", asset)
    return True


def _upsert(repository, table, row, keys, counters, prefix=""):
    existing = repository.get(table, **{keys[0]: row[keys[0]]})
    if not existing:
        repository.put(table, row)
        counters[prefix + "created"] += 1
        return True
    compare = {
        k: v
        for k, v in row.items()
        if k not in ("version", "created_at", "updated_at")
    }
    if all(existing.get(k) == v for k, v in compare.items()):
        counters[prefix + "unchanged"] += 1
        return False
    repository.put(table, row)
    counters[prefix + "updated"] += 1
    return True


def _apply(repository, manifest, audio_dir):
    counters = {
        "papers_created": 0,
        "papers_updated": 0,
        "papers_unchanged": 0,
        "sections_created": 0,
        "sections_updated": 0,
        "sections_unchanged": 0,
        "questions_created": 0,
        "questions_updated": 0,
        "questions_unchanged": 0,
        "assets_added": 0,
        "audio_reused": 0,
    }
    timestamp = now()
    for paper in manifest.papers:
        asset_id = None
        if paper.audio:
            if _upload_audio(paper.audio, audio_dir, repository):
                counters["assets_added"] += 1
            else:
                counters["audio_reused"] += 1
            asset_id = paper.audio.asset_id
        existing_paper = repository.get("exam_papers", id=paper.id)
        row = {
            "id": paper.id,
            "level": paper.level,
            "exam_date": paper.exam_date,
            "paper_no": paper.paper_no,
            "title": paper.title,
            "audio_asset_id": asset_id,
            "source_note": paper.source_note,
            "status": paper.status,
            "version": (existing_paper["version"] + 1) if existing_paper else 1,
            "created_at": existing_paper["created_at"] if existing_paper else timestamp,
            "updated_at": timestamp,
        }
        _upsert(repository, "exam_papers", row, ("id",), counters, "papers_")
        for section in paper.sections:
            answers = section.questions
            section_row = {
                "id": section.id,
                "paper_id": paper.id,
                "kind": section.kind,
                "title": section.title,
                "subtitle": section.subtitle,
                "instructions": section.instructions,
                "passage_title": section.passage_title,
                "passage_text": section.passage_text,
                "bank": [option.model_dump() for option in section.bank],
                "transcript": section.transcript,
                "audio_start_ms": section.audio_start_ms,
                "audio_end_ms": section.audio_end_ms,
                "question_count": len(answers),
                "score": round(sum(q.score for q in answers), 2),
                "order_index": section.order_index,
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            existing_section = repository.get("exam_sections", id=section.id)
            if existing_section:
                section_row["created_at"] = existing_section["created_at"]
            _upsert(
                repository, "exam_sections", section_row, ("id",), counters, "sections_"
            )
            for question in answers:
                question_row = {
                    "id": question.id,
                    "section_id": section.id,
                    "number": question.number,
                    "stem": question.stem,
                    "options": [option.model_dump() for option in question.options],
                    "answer_kind": question.answer_kind,
                    "score": question.score,
                    "order_index": question.order_index,
                    "created_at": timestamp,
                }
                existing_question = repository.get(
                    "exam_questions", id=question.id
                )
                if existing_question:
                    question_row["created_at"] = existing_question["created_at"]
                _upsert(
                    repository,
                    "exam_questions",
                    question_row,
                    ("id",),
                    counters,
                    "questions_",
                )
                existing_answer = repository.get(
                    "exam_question_answers", question_id=question.id
                )
                answer_row = {
                    "question_id": question.id,
                    "correct_options": question.correct_options,
                    "answer_text": question.answer_text,
                    "explanation": question.explanation,
                }
                if existing_answer and all(
                    existing_answer.get(k) == v for k, v in answer_row.items()
                ):
                    pass
                else:
                    repository.put("exam_question_answers", answer_row)
    return counters


def import_exam_manifest(manifest_data, audio_dir, dry_run=False):
    manifest = ExamManifest.model_validate(manifest_data)
    # Validate every audio file before opening a write transaction so a bad
    # pack cannot leave a half-imported paper behind.
    for paper in manifest.papers:
        if paper.audio:
            _read_audio(paper.audio, audio_dir)
    if dry_run:
        existing_papers = {
            row["id"] for row in store.list("exam_papers")
        }
        return {
            "dry_run": True,
            "papers": len(manifest.papers),
            "new_papers": sum(p.id not in existing_papers for p in manifest.papers),
            "sections": sum(len(p.sections) for p in manifest.papers),
            "questions": sum(
                len(s.questions) for p in manifest.papers for s in p.sections
            ),
        }
    if hasattr(store, "transaction"):
        with store.transaction() as tx:
            return _apply(tx, manifest, audio_dir)
    return _apply(store, manifest, audio_dir)
