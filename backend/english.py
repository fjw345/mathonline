"""英语四六级真题：答题组、判分和公开序列化。

一组（section）对应原卷的一次“答题”：阅读 A 篇带 4 道小题、听力 Section A
带 7 道小题。文章、词库、听力和原文放在组上，组内保留原卷题号。答案单独
存放，只有提交过本组之后才会出现在响应里。
"""

from __future__ import annotations

from uuid import uuid4

LEVELS = ("cet4", "cet6")
LEVEL_NAMES = {
    "cet4": "大学英语四级",
    "cet6": "大学英语六级",
}
LEVEL_SHORT = {"cet4": "四级", "cet6": "六级"}

PARTS = ("writing", "listening", "reading", "translation")
PART_NAMES = {
    "writing": "写作",
    "listening": "听力理解",
    "reading": "阅读理解",
    "translation": "翻译",
}

KIND_META = {
    "writing": {"name": "写作", "short": "写作", "part": "writing"},
    "listening_news": {
        "name": "听力 · 新闻报道",
        "short": "听力新闻",
        "part": "listening",
    },
    "listening_conversation": {
        "name": "听力 · 长对话",
        "short": "听力对话",
        "part": "listening",
    },
    "listening_passage": {
        "name": "听力 · 听力篇章",
        "short": "听力篇章",
        "part": "listening",
    },
    "banked_cloze": {"name": "选词填空", "short": "选词填空", "part": "reading"},
    "matching": {"name": "长篇阅读 · 匹配", "short": "长篇阅读", "part": "reading"},
    "careful_reading": {
        "name": "仔细阅读",
        "short": "仔细阅读",
        "part": "reading",
    },
    "translation": {"name": "翻译", "short": "翻译", "part": "translation"},
}
KINDS = tuple(KIND_META)

# 选词填空与长篇阅读共用组内词库/段落字母，题目本身不再重复 A)-O) 选项。
BANK_KINDS = ("banked_cloze", "matching")
TEXT_KINDS = ("writing", "translation")


def kind_part(kind: str) -> str:
    return KIND_META.get(kind, {}).get("part", "reading")


def kind_name(kind: str) -> str:
    return KIND_META.get(kind, {}).get("name", kind)


def level_short(level: str) -> str:
    return LEVEL_SHORT.get(level, level)


def audio_payload(paper, section):
    if not paper.get("audio_asset_id") or kind_part(section["kind"]) != "listening":
        return None
    return {
        "url": f"/api/v1/english/audio/{paper['id']}",
        "start_ms": section.get("audio_start_ms") or 0,
        "end_ms": section.get("audio_end_ms"),
    }


def attempt_payload(attempt):
    if not attempt:
        return None
    return {
        "status": attempt["status"],
        "answers": attempt.get("answers") or {},
        "score": attempt.get("score") or 0,
        "max_score": attempt.get("max_score") or 0,
        "best_score": attempt.get("best_score"),
        "attempt_no": attempt.get("attempt_no") or 1,
        "revision": attempt.get("revision") or 1,
        "submitted_at": attempt.get("submitted_at"),
        "updated_at": attempt.get("updated_at"),
    }


def section_summary(section, paper, attempt=None):
    meta = KIND_META.get(section["kind"], {})
    return {
        "id": section["id"],
        "paper_id": paper["id"],
        "paper_title": paper["title"],
        "level": paper["level"],
        "level_name": LEVEL_NAMES.get(paper["level"], paper["level"]),
        "level_short": level_short(paper["level"]),
        "exam_date": paper["exam_date"],
        "paper_no": paper["paper_no"],
        "kind": section["kind"],
        "kind_name": kind_name(section["kind"]),
        "part": meta.get("part", "reading"),
        "part_name": PART_NAMES.get(meta.get("part", "reading"), "阅读"),
        "title": section["title"],
        "subtitle": section.get("subtitle", ""),
        "question_count": section.get("question_count") or 0,
        "score": section.get("score") or 0,
        "audio": audio_payload(paper, section),
        "progress": public_attempt(attempt),
    }


def public_attempt(attempt):
    if not attempt:
        return None
    return {
        "status": attempt["status"],
        "score": attempt.get("score") or 0,
        "max_score": attempt.get("max_score") or 0,
        "best_score": attempt.get("best_score"),
        "revision": attempt.get("revision") or 1,
        "submitted_at": attempt.get("submitted_at"),
    }


def question_payload(question):
    return {
        "id": question["id"],
        "number": question["number"],
        "stem": question.get("stem", ""),
        "options": question.get("options") or [],
        "answer_kind": question.get("answer_kind", "choice"),
        "score": question.get("score") or 0,
    }


def section_detail(section, paper, questions, answers, attempt):
    """One section with questions; answers only after this user submitted it."""
    data = section_summary(section, paper, attempt)
    data.update(
        {
            "instructions": section.get("instructions", ""),
            "passage_title": section.get("passage_title", ""),
            "passage_text": section.get("passage_text", ""),
            "bank": section.get("bank") or [],
            "questions": [question_payload(q) for q in questions],
            "saved_answers": (attempt or {}).get("answers") or {},
            "answers": None,
            "transcript": "",
        }
    )
    if attempt and attempt["status"] == "submitted":
        data["transcript"] = section.get("transcript", "")
        data["answers"] = graded_details(
            questions, answers, attempt.get("answers") or {}
        )
    return data


def normalize_answers(raw, questions, bank):
    """Validate a user's answer map and return a canonical copy.

    Keys are original question numbers as strings; values are lists because
    text answers are stored the same way (one string). Choice answers are
    upper-cased and de-duplicated. Unknown numbers or options are rejected.
    """
    by_number = {str(q["number"]): q for q in questions}
    allowed_bank = {item["key"] for item in (bank or [])}
    cleaned = {}
    for raw_number, values in (raw or {}).items():
        number = str(raw_number).strip()
        question = by_number.get(number)
        if not question:
            raise ValueError(f"没有第 {number} 题。")
        if not isinstance(values, list) or len(values) > 26:
            raise ValueError(f"第 {number} 题答案格式不正确。")
        if question.get("answer_kind") == "text":
            text = "\n".join(str(v) for v in values).strip()
            if len(text) > 5000:
                raise ValueError(f"第 {number} 题答案过长。")
            if text:
                cleaned[number] = [text]
            continue
        options = {item["key"] for item in (question.get("options") or [])}
        options = options or allowed_bank
        picked = []
        for value in values:
            key = str(value).strip().upper()
            if not key:
                continue
            if options and key not in options:
                raise ValueError(f"第 {number} 题的选项 {key} 不存在。")
            if key not in picked:
                picked.append(key)
        if picked:
            cleaned[number] = sorted(picked)
    return cleaned


def graded_details(questions, answers, user_answers):
    correct_by_id = {a["question_id"]: a for a in answers}
    details = []
    for q in questions:
        key = correct_by_id.get(q["id"], {})
        picked = user_answers.get(str(q["number"])) or []
        correct_options = key.get("correct_options") or []
        answer_kind = q.get("answer_kind", "choice")
        if answer_kind == "text":
            correct = None
        elif correct_options:
            correct = sorted(picked) == sorted(correct_options)
        else:
            correct = False
        details.append(
            {
                "number": q["number"],
                "question_id": q["id"],
                "selected": picked,
                "answer_kind": answer_kind,
                "correct": correct,
                "correct_options": correct_options,
                "answer_text": key.get("answer_text", ""),
                "explanation": key.get("explanation", ""),
                "score": q.get("score") or 0,
            }
        )
    return details


def grade(questions, answers, user_answers):
    """Score objective questions; writing/translation are completion only."""
    correct_by_id = {a["question_id"]: a for a in answers}
    score = 0.0
    max_score = 0.0
    correct_count = 0
    objective = 0
    for q in questions:
        if q.get("answer_kind") == "text":
            continue
        objective += 1
        value = q.get("score") or 0
        max_score += value
        picked = user_answers.get(str(q["number"])) or []
        correct_options = correct_by_id.get(q["id"], {}).get("correct_options") or []
        if correct_options and sorted(picked) == sorted(correct_options):
            score += value
            correct_count += 1
    return {
        "score": round(score, 2),
        "max_score": round(max_score, 2),
        "correct": correct_count,
        "objective": objective,
    }


def catalog(repository, user=None):
    papers = [
        p for p in repository.list("exam_papers") if p["status"] == "published"
    ]
    paper_by_id = {p["id"]: p for p in papers}
    sections = [
        s for s in repository.list("exam_sections") if s["paper_id"] in paper_by_id
    ]
    attempts = {}
    if user:
        attempts = {
            a["section_id"]: a
            for a in repository.list("exam_attempts", user_id=user["id"])
        }
    section_by_paper = {}
    for section in sections:
        section_by_paper.setdefault(section["paper_id"], []).append(section)
    years = {}
    kinds = {kind: 0 for kind in KINDS}
    parts = {part: 0 for part in PARTS}
    levels = {level: 0 for level in LEVELS}
    total_questions = 0
    for section in sections:
        paper = paper_by_id[section["paper_id"]]
        years[paper["exam_date"]] = years.get(paper["exam_date"], 0) + 1
        kinds[section["kind"]] = kinds.get(section["kind"], 0) + 1
        part = kind_part(section["kind"])
        parts[part] = parts.get(part, 0) + 1
        levels[paper["level"]] = levels.get(paper["level"], 0) + 1
        total_questions += section.get("question_count") or 0
    attempted = sum(1 for a in attempts.values() if a["status"] == "submitted")
    return {
        "total_papers": len(papers),
        "total_sections": len(sections),
        "total_questions": total_questions,
        "practiced_sections": attempted,
        "levels": [
            {
                "code": level,
                "name": LEVEL_NAMES[level],
                "short": LEVEL_SHORT[level],
                "count": levels[level],
            }
            for level in LEVELS
        ],
        "parts": [
            {"code": part, "name": PART_NAMES[part], "count": parts[part]}
            for part in PARTS
        ],
        "types": [
            {
                "code": kind,
                "name": KIND_META[kind]["name"],
                "short": KIND_META[kind]["short"],
                "part": KIND_META[kind]["part"],
                "count": kinds[kind],
            }
            for kind in KINDS
        ],
        "years": [
            {
                "value": date,
                "label": f"{date[:4]}年{int(date[5:])}月",
                "count": count,
            }
            for date, count in sorted(years.items(), reverse=True)
        ],
        "papers": [
            {
                "id": paper["id"],
                "level": paper["level"],
                "level_short": level_short(paper["level"]),
                "exam_date": paper["exam_date"],
                "paper_no": paper["paper_no"],
                "title": paper["title"],
                "section_count": len(section_by_paper.get(paper["id"], [])),
                "question_count": sum(
                    s.get("question_count") or 0
                    for s in section_by_paper.get(paper["id"], [])
                ),
            }
            for paper in sorted(
                papers,
                key=lambda p: (p["exam_date"], p["paper_no"]),
                reverse=True,
            )
        ],
    }


def section_page(repository, user, level="", kind="", year="", q="", page=1,
                 page_size=12):
    papers = [
        p for p in repository.list("exam_papers") if p["status"] == "published"
    ]
    paper_by_id = {p["id"]: p for p in papers}
    sections = [
        s for s in repository.list("exam_sections") if s["paper_id"] in paper_by_id
    ]
    attempts = {}
    if user:
        attempts = {
            a["section_id"]: a
            for a in repository.list("exam_attempts", user_id=user["id"])
        }
    term = (q or "").strip().lower()
    items = []
    for section in sections:
        paper = paper_by_id[section["paper_id"]]
        if level and paper["level"] != level:
            continue
        if kind and section["kind"] != kind:
            continue
        if year and not paper["exam_date"].startswith(year):
            continue
        if term:
            haystack = " ".join(
                [
                    paper["title"],
                    section["title"],
                    section.get("subtitle", ""),
                    section.get("passage_title", ""),
                    KIND_META.get(section["kind"], {}).get("name", ""),
                    LEVEL_NAMES.get(paper["level"], ""),
                ]
            ).lower()
            if term not in haystack:
                continue
        items.append((paper, section))
    # Stable multi-pass sort: date desc, level asc, paper asc, group order asc.
    items.sort(key=lambda pair: pair[1]["order_index"])
    items.sort(key=lambda pair: (pair[0]["level"], pair[0]["paper_no"]))
    items.sort(key=lambda pair: pair[0]["exam_date"], reverse=True)
    total = len(items)
    page = max(1, page)
    start = (page - 1) * page_size
    rows = [
        section_summary(section, paper, attempts.get(section["id"]))
        for paper, section in items[start : start + page_size]
    ]
    return {"total": total, "page": page, "page_size": page_size, "items": rows}


def new_attempt(user, section, questions, answers, prior=None):
    """Build the row for a draft or a submitted attempt."""
    from .auth import now

    timestamp = now()
    graded = grade(questions, answers, {})
    return {
        "id": prior["id"] if prior else str(uuid4()),
        "user_id": user["id"],
        "section_id": section["id"],
        "answers": {},
        "status": "draft",
        "score": 0,
        "max_score": graded["max_score"],
        "best_score": prior.get("best_score") if prior else None,
        "attempt_no": prior.get("attempt_no") if prior else 1,
        "revision": (prior.get("revision") if prior else 0) + 1,
        "submitted_at": None,
        "created_at": prior["created_at"] if prior else timestamp,
        "updated_at": timestamp,
    }


def apply_submission(row, questions, answer_rows, retake=False):
    graded = grade(questions, answer_rows, row.get("answers") or {})
    row["status"] = "submitted"
    row["score"] = graded["score"]
    row["max_score"] = graded["max_score"]
    row["best_score"] = max(
        graded["score"], row.get("best_score") or 0
    ) if graded["max_score"] else row.get("best_score")
    if retake:
        row["attempt_no"] = (row.get("attempt_no") or 1) + 1
    from .auth import now

    row["submitted_at"] = now()
    row["updated_at"] = row["submitted_at"]
    return graded
