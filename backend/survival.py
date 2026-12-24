"""生存模式 v2 引擎：全题型（选择/填空/解答）连续闯关、AI 逐点判分与排行榜。"""

import logging
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException

from . import ai, domain, grading, rate_limit, topics, vision
from .auth import avatar_url, now
from .store import atomic_store, read_store

RULE_VERSION = "v2-all"
INITIAL_HP_HALF = 16
MAX_HP_HALF = 20
DELTA_CORRECT_HALF = 1
DELTA_SOLUTION_CORRECT_HALF = 2
DELTA_SOLUTION_PARTIAL_HALF = 0
DELTA_WRONG_HALF = -2
PARTIAL_THRESHOLD = 0.6
MAX_SUBMISSION_IMAGES = 5
MIN_CANDIDATES = 10
MAX_LEADERBOARD_ITEMS = 50
MAX_RECENT_HISTORY = 10
ALLOWED_TYPES = ("choice", "blank", "solution")
AI_TYPES = ("blank", "solution")
BJ_TZ = timezone(timedelta(hours=8))

TRACKS = [
    {
        "id": "all-math",
        "label": "综合数学",
        "description": "覆盖全部已发布数学选择、填空与解答题",
        "tags": [],
        "types": ["choice", "blank", "solution"],
    },
    {
        "id": "kaoyan-1",
        "label": "考研数学一",
        "description": "考研数学一历年选择、填空与解答题",
        "tags": ["考研数学一"],
        "types": ["choice", "blank", "solution"],
    },
    {
        "id": "kaoyan-2",
        "label": "考研数学二",
        "description": "考研数学二历年选择、填空与解答题",
        "tags": ["考研数学二"],
        "types": ["choice", "blank", "solution"],
    },
    {
        "id": "kaoyan-3",
        "label": "考研数学三",
        "description": "考研数学三历年选择、填空与解答题",
        "tags": ["考研数学三"],
        "types": ["choice", "blank", "solution"],
    },
    {
        "id": "cmc-nonmath",
        "label": "数学竞赛·非数",
        "description": "全国大学生数学竞赛非数学类填空与解答题",
        "tags": ["全国大学生数学竞赛·非数"],
        "types": ["choice", "blank", "solution"],
    },
    {
        "id": "bjtu-calc-1",
        "label": "北交期末·微积分上",
        "description": "北交微积分（上）期末选择、填空与解答题",
        "tags": ["北交期末·微积分上"],
        "types": ["choice", "blank", "solution"],
    },
    {
        "id": "bjtu-linear",
        "label": "北交期末·线性代数",
        "description": "北交线性代数期末选择、填空与解答题",
        "tags": ["北交期末·线性代数"],
        "types": ["choice", "blank", "solution"],
    },
    {
        "id": "bjtu-prob",
        "label": "北交期末·概率论",
        "description": "北交概率论期末选择、填空与解答题",
        "tags": ["北交期末·概率论"],
        "types": ["choice", "blank", "solution"],
    },
]
TRACK_BY_ID = {track["id"]: track for track in TRACKS}


def _repo(repository):
    return repository or domain.store


def _parse_iso(value):
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _period_start_utc(period, reference_utc=None):
    if period == "all":
        return None
    ref = reference_utc or datetime.now(timezone.utc)
    bj = ref.astimezone(BJ_TZ)
    if period == "week":
        start_bj = (bj - timedelta(days=bj.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
    elif period == "month":
        start_bj = bj.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        raise HTTPException(400, "无效的榜单周期。")
    return start_bj.astimezone(timezone.utc)


def _is_eligible(problem, answer):
    if not problem or not domain.visible(problem):
        return False
    kind = problem.get("type")
    if kind not in ALLOWED_TYPES:
        return False
    if not (problem.get("question_text") or "").strip():
        return False
    if not answer:
        return False
    if kind == "choice":
        opts = problem.get("choice_options") or []
        correct = answer.get("correct_options") or []
        return bool(opts) and bool(correct) and set(correct) <= set(opts)
    return bool((answer.get("text") or "").strip())


def _sanitize_custom_filters(raw_filters):
    raw = raw_filters or {}
    cleaned = {}
    for key in ("year", "tag", "knowledge", "q"):
        val = raw.get(key)
        if val is not None and str(val).strip():
            cleaned[key] = str(val).strip()
    raw_type = raw.get("type")
    if raw_type:
        parts = (
            raw_type.split(",")
            if isinstance(raw_type, str)
            else [str(x) for x in raw_type]
        )
        valid_types = [t for t in parts if t in ALLOWED_TYPES]
        cleaned["type"] = ",".join(valid_types) if valid_types else "__none__"
    else:
        cleaned["type"] = ",".join(ALLOWED_TYPES)
    return cleaned


def _custom_track_label(filters):
    parts = []
    if filters.get("tag"):
        parts.append(filters["tag"])
    if filters.get("year"):
        parts.append(f"{filters['year']}年")
    if filters.get("type") and filters["type"] != ",".join(ALLOWED_TYPES):
        names = {"choice": "选择题", "blank": "填空题", "solution": "解答题"}
        parts.append(
            "/".join(names.get(t, t) for t in filters["type"].split(","))
        )
    if filters.get("knowledge"):
        codes = topics.parse_filter(filters["knowledge"])
        parts.append("、".join(topics.name_for(c) for c in codes) or filters["knowledge"])
    if filters.get("q"):
        parts.append(f"关键词:{filters['q']}")
    return "自由练习 · " + (" / ".join(parts) if parts else "全题型")


def _answers_map(repository):
    return {a["problem_id"]: a for a in repository.list("problem_answers")}


def eligible_problems(filters, repository=None, answers_by_id=None):
    repository = _repo(repository)
    cleaned = _sanitize_custom_filters(filters)
    if cleaned.get("type") == "__none__":
        return []
    rows = domain.filtered(cleaned, repository)
    answers = answers_by_id if answers_by_id is not None else _answers_map(repository)
    return [p for p in rows if _is_eligible(p, answers.get(p["id"]))]


def _load_problems_map(ids, repository):
    wanted = [pid for pid in dict.fromkeys(ids) if pid]
    if not wanted:
        return {}
    with read_store(repository) as reader:
        if hasattr(reader, "prime"):
            reader.prime("problems", wanted)
            return {
                pid: reader.get("problems", id=pid)
                for pid in wanted
                if reader.get("problems", id=pid)
            }
        rows = reader.list("problems")
    index = {row["id"]: row for row in rows}
    return {pid: index[pid] for pid in wanted if pid in index}


def _load_answers_map(ids, repository):
    wanted = [pid for pid in dict.fromkeys(ids) if pid]
    if not wanted:
        return {}
    with read_store(repository) as reader:
        if hasattr(reader, "prime"):
            reader.prime("problem_answers", wanted, "problem_id")
            return {
                pid: reader.get("problem_answers", problem_id=pid)
                for pid in wanted
                if reader.get("problem_answers", problem_id=pid)
            }
        rows = reader.list("problem_answers")
    index = {row["problem_id"]: row for row in rows}
    return {pid: index[pid] for pid in wanted if pid in index}


def _asset_info(aid, repository):
    asset = repository.get("media_assets", id=aid)
    if not asset:
        return None
    return {
        "id": aid,
        "url": getattr(repository, "image_urls", {}).get(aid, f"/api/v1/media/{aid}"),
        "width": asset["width"],
        "height": asset["height"],
    }


def _serialize_answer(answer_row, repository):
    if not answer_row:
        return None
    imgs = []
    with read_store(repository) as reader:
        if hasattr(reader, "prime") and answer_row.get("images"):
            reader.prime("media_assets", answer_row["images"])
        for aid in answer_row.get("images") or []:
            info = _asset_info(aid, reader)
            if info:
                imgs.append(info)
    return {
        "text": answer_row.get("text", ""),
        "correct_options": answer_row.get("correct_options") or [],
        "images": imgs,
        "provenance": answer_row.get("provenance", ""),
    }


def _public_run(run):
    settled = run.get("settled_count") or 0
    passed = run.get("passed_count") or 0
    accuracy = (passed / settled) if settled > 0 else None
    return {
        "id": run["id"],
        "mode": run["mode"],
        "track_id": run["track_id"],
        "track_label": run["track_label"],
        "filters": run.get("filters") or {},
        "rule_version": run["rule_version"],
        "grading_model": run.get("grading_model") or "",
        "status": run["status"],
        "end_reason": run.get("end_reason") or "",
        "hp_half": run["hp_half"],
        "max_hp_half": run["max_hp_half"],
        "hp": run["hp_half"] / 2.0,
        "max_hp": run["max_hp_half"] / 2.0,
        "current_index": run["current_index"],
        "total_count": run["total_count"],
        "passed_count": passed,
        "settled_count": settled,
        "voided_count": run.get("voided_count") or 0,
        "accuracy": accuracy,
        "started_at": run["started_at"],
        "finished_at": run.get("finished_at"),
        "updated_at": run["updated_at"],
    }


def _submitted_images_info(detail, repository):
    ids = (detail or {}).get("image_ids") or []
    if not ids or repository is None:
        return []
    result = []
    with read_store(repository) as reader:
        if hasattr(reader, "prime"):
            reader.prime("media_assets", ids)
        for aid in ids:
            info = _asset_info(aid, reader)
            if info:
                result.append(info)
    return result


def _serialize_item(
    item, problem, answer_payload=None, include_answer=False, repository=None
):
    knowledge = (
        topics.resolve(
            problem.get("knowledge_points") or [], problem.get("subject")
        )
        if problem
        else []
    )
    detail = item.get("grading_detail") or {}
    payload = {
        "id": item["id"],
        "seq": item["seq"],
        "problem_id": item["problem_id"],
        "problem_version": item["problem_version"],
        "problem_type": item["problem_type"],
        "status": item["status"],
        "outcome": item["outcome"],
        "hp_delta_half": item["hp_delta_half"],
        "hp_delta": item["hp_delta_half"] / 2.0,
        "hp_after_half": item["hp_after_half"],
        "hp_after": item["hp_after_half"] / 2.0,
        "submitted_text": item.get("submitted_text") or "",
        "submitted_options": item.get("submitted_options") or [],
        "submitted_images": _submitted_images_info(detail, repository),
        "grading_source": item.get("grading_source") or "",
        "grading_model": item.get("grading_model") or "",
        "score": item.get("score") or 0,
        "max_score": item.get("max_score") or 1,
        "grading_detail": detail,
        "settled_at": item.get("settled_at"),
        "title": problem.get("title", "题目已删除") if problem else "题目已删除",
        "year": problem.get("year", 0) if problem else 0,
        "tags": problem.get("tags", []) if problem else [],
        "knowledge_points": knowledge,
        "question_text": problem.get("question_text", "") if problem else "",
        "choice_options": problem.get("choice_options", []) if problem else [],
        "multiple": bool(problem.get("multiple", False)) if problem else False,
    }
    if include_answer and answer_payload is not None:
        payload["answer"] = answer_payload
    return payload


def _run_rank_key(run):
    settled = run.get("settled_count") or 1
    passed = run.get("passed_count") or 0
    return (
        -passed,
        -(passed / settled),
        -run["hp_half"],
        _parse_iso(run.get("finished_at")),
    )


def _track_candidates(track, eligible):
    tags = set(track["tags"])
    types = set(track["types"])
    rows = []
    for p in eligible:
        if p.get("type") not in types:
            continue
        if tags and not (tags & set(p.get("tags") or [])):
            continue
        rows.append(p)
    return rows


def overview(user=None, repository=None):
    repository = _repo(repository)
    all_problems = [p for p in repository.list("problems") if domain.visible(p)]
    answers = _answers_map(repository)
    eligible = [p for p in all_problems if _is_eligible(p, answers.get(p["id"]))]

    user_runs = repository.list("survival_runs", user_id=user["id"]) if user else []
    active_raw = next((r for r in user_runs if r["status"] == "active"), None)
    finished_runs = [r for r in user_runs if r["status"] == "finished"]
    finished_runs.sort(key=lambda r: _parse_iso(r.get("finished_at")), reverse=True)

    best_by_track = {}
    for r in finished_runs:
        if (
            r["mode"] != "ranked"
            or r["rule_version"] != RULE_VERSION
            or (r.get("settled_count") or 0) < 1
        ):
            continue
        tid = r["track_id"]
        if tid not in best_by_track or _run_rank_key(r) < _run_rank_key(best_by_track[tid]):
            best_by_track[tid] = r

    track_cards = []
    for track in TRACKS:
        rows = _track_candidates(track, eligible)
        choice_count = sum(1 for p in rows if p["type"] == "choice")
        blank_count = sum(1 for p in rows if p["type"] == "blank")
        solution_count = sum(1 for p in rows if p["type"] == "solution")
        best = best_by_track.get(track["id"])
        track_cards.append(
            {
                "id": track["id"],
                "label": track["label"],
                "description": track["description"],
                "types": track["types"],
                "total_count": len(rows),
                "choice_count": choice_count,
                "blank_count": blank_count,
                "solution_count": solution_count,
                "ready": len(rows) >= MIN_CANDIDATES,
                "needs_ai": (blank_count + solution_count) > 0,
                "best_run": _public_run(best) if best else None,
            }
        )

    knowledge_counts = {}
    for p in eligible:
        for code in p.get("knowledge_points") or []:
            if topics.knows(code):
                knowledge_counts[code] = knowledge_counts.get(code, 0) + 1
    catalog = {
        "total": len(eligible),
        "years": sorted({p["year"] for p in eligible}, reverse=True),
        "tags": sorted({t for p in eligible for t in (p.get("tags") or [])}),
        "knowledge": [
            {**item, "count": knowledge_counts.get(item["code"], 0)}
            for item in topics.catalog()
            if knowledge_counts.get(item["code"], 0) > 0
        ],
    }

    return {
        "rule_version": RULE_VERSION,
        "initial_hp": INITIAL_HP_HALF / 2.0,
        "max_hp": MAX_HP_HALF / 2.0,
        "min_candidates": MIN_CANDIDATES,
        "public_ai_available": ai.public_enabled(),
        "public_vision_available": ai.public_vision_enabled(),
        "public_ai_reason": ai.public_reason(),
        "public_model": ai.config.AI_MODEL if ai.public_enabled() else "",
        "user_ai_available": ai.enabled(),
        "tracks": track_cards,
        "active_run": _public_run(active_raw) if active_raw else None,
        "recent_runs": [_public_run(r) for r in finished_runs[:MAX_RECENT_HISTORY]],
        "catalog": catalog,
    }


def start_run(user, mode, track_id="", filters=None, repository=None):
    repository = _repo(repository)
    if mode not in ("ranked", "custom"):
        raise HTTPException(400, "无效的挑战模式。")
    existing = repository.get("survival_runs", user_id=user["id"], status="active")
    if existing:
        raise HTTPException(409, "你还有一轮进行中的挑战，请先继续或结束当前挑战。")

    if mode == "ranked":
        track = TRACK_BY_ID.get(track_id)
        if not track:
            raise HTTPException(400, "无效的预设赛道。")
        run_filters = {"type": ",".join(track["types"])}
        if track["tags"]:
            run_filters["tag"] = ",".join(track["tags"])
        track_label = track["label"]
    else:
        track_id = ""
        run_filters = _sanitize_custom_filters(filters)
        track_label = _custom_track_label(run_filters)

    candidates = eligible_problems(run_filters, repository)
    if len(candidates) < MIN_CANDIDATES:
        raise HTTPException(
            400,
            f"当前范围内仅 {len(candidates)} 道可判分题目，至少需要 {MIN_CANDIDATES} 道才能开局。",
        )

    has_ai_type = any(p["type"] in AI_TYPES for p in candidates)
    if mode == "ranked" and has_ai_type and not ai.public_enabled():
        raise HTTPException(
            503,
            ai.public_reason() or "公共 AI 判题暂不可用，暂不能开启包含填空或解答题的计榜挑战。",
        )

    shuffled = list(candidates)
    secrets.SystemRandom().shuffle(shuffled)

    ts = now()
    run_id = str(uuid4())
    grading_model = (
        ai.config.AI_MODEL
        if (mode == "ranked" and has_ai_type and ai.public_enabled())
        else ""
    )
    run = {
        "id": run_id,
        "user_id": user["id"],
        "mode": mode,
        "track_id": track_id,
        "track_label": track_label,
        "filters": run_filters,
        "rule_version": RULE_VERSION,
        "grading_model": grading_model,
        "status": "active",
        "end_reason": "",
        "hp_half": INITIAL_HP_HALF,
        "max_hp_half": MAX_HP_HALF,
        "current_index": 0,
        "total_count": len(shuffled),
        "passed_count": 0,
        "settled_count": 0,
        "voided_count": 0,
        "started_at": ts,
        "finished_at": None,
        "updated_at": ts,
    }
    item_rows = [
        {
            "id": f"{run_id}:{seq}",
            "run_id": run_id,
            "seq": seq,
            "problem_id": problem["id"],
            "problem_version": problem["version"],
            "problem_type": problem["type"],
            "status": "current" if seq == 0 else "pending",
            "outcome": "",
            "hp_delta_half": 0,
            "hp_after_half": INITIAL_HP_HALF if seq == 0 else 0,
            "submitted_text": "",
            "submitted_options": [],
            "grading_source": "",
            "grading_model": "",
            "score": 0,
            "max_score": 1,
            "grading_detail": {},
            "settled_at": None,
        }
        for seq, problem in enumerate(shuffled)
    ]

    with atomic_store(repository) as tx:
        if tx.get("survival_runs", user_id=user["id"], status="active"):
            raise HTTPException(409, "你还有一轮进行中的挑战，请先继续或结束当前挑战。")
        tx.put("survival_runs", run)
        tx.put_many("survival_run_items", item_rows)

    return {
        "run": _public_run(run),
        "current_item": _serialize_item(item_rows[0], shuffled[0], None, False),
    }


def _problem_is_still_valid(item, problem, answer):
    return (
        bool(problem)
        and problem["version"] == item["problem_version"]
        and _is_eligible(problem, answer)
    )


def _advance_from_pending(run, items, problems_map, answers_map, repository):
    """从 current_index+1 起定位下一道有效题目；失效题目自动作废，耗尽则结束挑战。"""
    ts = now()
    changed_items = []
    next_item = None
    next_problem = None

    for candidate in items:
        if candidate["seq"] <= run["current_index"]:
            continue
        if candidate["status"] != "pending":
            continue
        p = problems_map.get(candidate["problem_id"])
        a = answers_map.get(candidate["problem_id"])
        if _problem_is_still_valid(candidate, p, a):
            candidate["status"] = "current"
            run["current_index"] = candidate["seq"]
            run["updated_at"] = ts
            changed_items.append(candidate)
            next_item = candidate
            next_problem = p
            break
        candidate["status"] = "voided"
        candidate["hp_delta_half"] = 0
        candidate["hp_after_half"] = run["hp_half"]
        candidate["settled_at"] = ts
        run["voided_count"] = (run.get("voided_count") or 0) + 1
        run["current_index"] = candidate["seq"]
        run["updated_at"] = ts
        changed_items.append(candidate)

    if next_item is None:
        run["status"] = "finished"
        run["end_reason"] = "exhausted"
        run["finished_at"] = ts
        run["updated_at"] = ts

    with atomic_store(repository) as tx:
        for row in changed_items:
            tx.put("survival_run_items", row)
        tx.put("survival_runs", run)

    return next_item, next_problem


def get_active(user, repository=None):
    repository = _repo(repository)
    run = repository.get("survival_runs", user_id=user["id"], status="active")
    if not run:
        return {"run": None, "current_item": None}

    items = sorted(
        repository.list("survival_run_items", run_id=run["id"]),
        key=lambda r: r["seq"],
    )
    current = next((i for i in items if i["seq"] == run["current_index"]), None)
    if not current:
        return {"run": _public_run(run), "current_item": None}

    pids = [i["problem_id"] for i in items if i["seq"] >= run["current_index"]]
    problems_map = _load_problems_map(pids, repository)
    answers_map = _load_answers_map(pids, repository)

    if current["status"] == "current":
        p = problems_map.get(current["problem_id"])
        a = answers_map.get(current["problem_id"])
        if not _problem_is_still_valid(current, p, a):
            ts = now()
            current["status"] = "voided"
            current["hp_delta_half"] = 0
            current["hp_after_half"] = run["hp_half"]
            current["settled_at"] = ts
            run["voided_count"] = (run.get("voided_count") or 0) + 1
            run["updated_at"] = ts
            with atomic_store(repository) as tx:
                tx.put("survival_run_items", current)
                tx.put("survival_runs", run)
            next_item, next_problem = _advance_from_pending(
                run, items, problems_map, answers_map, repository
            )
            if next_item is None:
                return {"run": _public_run(run), "current_item": None}
            return {
                "run": _public_run(run),
                "current_item": _serialize_item(next_item, next_problem, None, False),
            }
        return {
            "run": _public_run(run),
            "current_item": _serialize_item(current, p, None, False),
        }

    # 当前题已经结算但尚未点击“下一题”
    p = problems_map.get(current["problem_id"])
    a = answers_map.get(current["problem_id"])
    include_answer = current["status"] == "settled"
    ans_payload = _serialize_answer(a, repository) if include_answer else None
    return {
        "run": _public_run(run),
        "current_item": _serialize_item(
            current, p, ans_payload, include_answer, repository
        ),
    }


def _validate_submission_images(image_ids, user, repository):
    ids = list(image_ids or [])
    if len(ids) > MAX_SUBMISSION_IMAGES:
        raise HTTPException(400, f"每题最多上传 {MAX_SUBMISSION_IMAGES} 张作答图片。")
    if len(set(ids)) != len(ids):
        raise HTTPException(400, "图片不可重复。")
    for aid in ids:
        asset = repository.get("media_assets", id=aid)
        if (
            not asset
            or asset.get("owner_id") != user["id"]
            or asset.get("purpose") != "submission"
        ):
            raise HTTPException(403, "图片不属于本次内容或当前用户。")
    return ids


def _transcribe_submission_images(run, user, image_ids, repository):
    if not image_ids:
        return {"available": True, "text": "", "reason": ""}
    try:
        if run["mode"] == "ranked":
            with ai.use_public_model():
                transcribed = vision.transcribe_images(user, image_ids, repository)
        else:
            transcribed = vision.transcribe_images(user, image_ids, repository)
    except vision.VisionUnavailable as exc:
        logging.getLogger("mathonline").warning(
            "Survival image transcription unavailable for run %s: %s",
            run["id"],
            type(exc).__name__,
        )
        return {
            "available": False,
            "text": "",
            "reason": str(exc) or "图片作答转写暂不可用，未扣生命，请重试。",
        }
    return {"available": True, "text": transcribed["text"], "reason": ""}


def _evaluate_blank(run, problem, answer, effective_text):
    verdict = grading.algorithmic_verdict(answer.get("text", ""), effective_text)
    if verdict is not None:
        return {
            "available": True,
            "correct": verdict == "correct",
            "source": "algorithm",
            "model": "",
            "reason": "",
        }
    if run["mode"] == "ranked":
        with ai.use_public_model():
            graded = grading.judge(problem, answer, effective_text)
            fallback_reason = grading.failure_reason() or ai.public_reason()
    else:
        graded = grading.judge(problem, answer, effective_text)
        fallback_reason = grading.failure_reason() or ai.reason()

    if graded is None:
        return {
            "available": False,
            "correct": False,
            "source": "",
            "model": "",
            "reason": fallback_reason or "判题服务暂时不可用，未扣生命，请重试。",
        }
    return {
        "available": True,
        "correct": graded["result"] == "correct",
        "source": "ai",
        "model": graded.get("model") or "",
        "reason": "",
    }


def _evaluate_solution(run, problem, answer, effective_text):
    if run["mode"] == "ranked":
        with ai.use_public_model():
            graded = grading.judge(problem, answer, effective_text)
            fallback_reason = grading.failure_reason() or ai.public_reason()
    else:
        graded = grading.judge(problem, answer, effective_text)
        fallback_reason = grading.failure_reason() or ai.reason()

    if graded is None:
        return {
            "available": False,
            "reason": fallback_reason or "判题服务暂时不可用，未扣生命，请重试。",
        }

    max_score = max(1, int(graded.get("max_score") or 1))
    score = int(graded.get("score") or 0)
    if score >= max_score:
        outcome = "correct"
        delta = DELTA_SOLUTION_CORRECT_HALF
    elif (score / max_score) >= PARTIAL_THRESHOLD:
        outcome = "partial"
        delta = DELTA_SOLUTION_PARTIAL_HALF
    else:
        outcome = "incorrect"
        delta = DELTA_WRONG_HALF

    return {
        "available": True,
        "outcome": outcome,
        "delta": delta,
        "score": score,
        "max_score": max_score,
        "points": graded.get("points") or [],
        "model": graded.get("model") or "",
        "reason": "",
    }


def _sync_learning_records(tx, user_id, problem, outcome, sub_text, image_ids, ts):
    """同步学习状态：不会写 answer_access，作答写 user_problem_progress；绝不触发每日打卡。"""
    if outcome == "give_up":
        old_access = tx.get(
            "answer_access", user_id=user_id, problem_id=problem["id"]
        )
        tx.put(
            "answer_access",
            {
                "id": old_access["id"]
                if old_access
                else f"{user_id}:{problem['id']}",
                "user_id": user_id,
                "problem_id": problem["id"],
                "created_at": ts,
            },
        )
        return

    progress_result = "correct" if outcome == "correct" else "incorrect"
    old = tx.get("user_problem_progress", user_id=user_id, problem_id=problem["id"])
    revision = (old["revision"] if old else 0) + 1
    ever_correct = bool(old and old.get("ever_correct")) or progress_result == "correct"
    ever_incorrect = (
        bool(old and old.get("ever_incorrect")) or progress_result == "incorrect"
    )
    correct_version = (
        problem["version"]
        if progress_result == "correct"
        else (old.get("correct_version") if old else None)
    )
    tx.put(
        "user_problem_progress",
        {
            "id": old["id"] if old else f"{user_id}:{problem['id']}",
            "user_id": user_id,
            "problem_id": problem["id"],
            "result": progress_result,
            "result_source": "survival",
            "ever_correct": ever_correct,
            "ever_incorrect": ever_incorrect,
            "correct_version": correct_version,
            "revision": revision,
            "problem_version": problem["version"],
            "text": sub_text,
            "image_ids": list(image_ids or []),
            "last_at": ts,
        },
    )


def submit_item(
    user,
    run_id,
    seq,
    selected_options=None,
    text="",
    image_ids=None,
    give_up=False,
    repository=None,
):
    repository = _repo(repository)
    run = repository.get("survival_runs", id=run_id)
    if not run:
        raise HTTPException(404, "挑战记录不存在。")
    if run["user_id"] != user["id"]:
        raise HTTPException(403, "无权操作他人的挑战。")
    if run["status"] != "active":
        raise HTTPException(409, "本轮挑战已结束。")

    item = repository.get("survival_run_items", id=f"{run_id}:{seq}")
    if (
        not item
        or seq != run["current_index"]
        or item["status"] != "current"
    ):
        raise HTTPException(409, "当前题目状态已变化，请刷新后继续。")

    if not rate_limit.allow("survival_submit:" + user["id"], 20, 60):
        raise HTTPException(429, "提交过于频繁，请稍后再试。")

    p = repository.get("problems", id=item["problem_id"])
    a = repository.get("problem_answers", problem_id=item["problem_id"])

    if not _problem_is_still_valid(item, p, a):
        ts = now()
        with atomic_store(repository) as tx:
            fresh_run = tx.get("survival_runs", id=run_id)
            fresh_item = tx.get("survival_run_items", id=item["id"])
            if (
                not fresh_run
                or fresh_run["status"] != "active"
                or fresh_run["current_index"] != seq
                or not fresh_item
                or fresh_item["status"] != "current"
            ):
                raise HTTPException(409, "当前题目状态已变化，请刷新后继续。")
            fresh_item["status"] = "voided"
            fresh_item["hp_delta_half"] = 0
            fresh_item["hp_after_half"] = fresh_run["hp_half"]
            fresh_item["settled_at"] = ts
            fresh_run["voided_count"] = (fresh_run.get("voided_count") or 0) + 1
            fresh_run["updated_at"] = ts
            tx.put("survival_run_items", fresh_item)
            tx.put("survival_runs", fresh_run)
        return {
            "available": True,
            "voided": True,
            "reason": "题目已更新或下架，本题作废不扣生命。",
            "run": _public_run(fresh_run),
            "item": _serialize_item(fresh_item, p, None, False),
            "answer": None,
        }

    sub_text = ""
    sub_opts = []
    sub_images = []
    max_score = 1
    grading_detail = {}
    if give_up:
        outcome = "give_up"
        delta = DELTA_WRONG_HALF
        grading_source = "give_up"
        grading_model = ""
        score = 0
        grading_detail = {"mode": "give_up"}
    elif item["problem_type"] == "choice":
        opts = set(selected_options or [])
        if (
            not opts
            or not opts <= set(p["choice_options"])
            or (not p["multiple"] and len(opts) != 1)
        ):
            raise HTTPException(400, "请选择有效选项。")
        is_correct = opts == set(a["correct_options"])
        outcome = "correct" if is_correct else "incorrect"
        delta = DELTA_CORRECT_HALF if is_correct else DELTA_WRONG_HALF
        grading_source = "choice"
        grading_model = ""
        score = 1 if is_correct else 0
        sub_opts = sorted(opts)
        sub_text = ", ".join(sub_opts)
        grading_detail = {"mode": "choice"}
    else:
        sub_images = _validate_submission_images(image_ids, user, repository)
        cleaned = (text or "").strip()
        if not cleaned and not sub_images:
            raise HTTPException(400, "请填写作答或上传作答图片。")
        transcribed = _transcribe_submission_images(run, user, sub_images, repository)
        if not transcribed["available"]:
            return {
                "available": False,
                "voided": False,
                "reason": transcribed["reason"],
                "run": _public_run(run),
                "item": _serialize_item(item, p, None, False, repository),
                "answer": None,
            }
        transcript = transcribed["text"]
        effective_text = (
            f"{cleaned}\n\n{transcript}" if (cleaned and transcript) else (cleaned or transcript)
        )
        if item["problem_type"] == "blank":
            verdict = _evaluate_blank(run, p, a, effective_text)
            if not verdict["available"]:
                logging.getLogger("mathonline").warning(
                    "Survival blank grading unavailable for run %s: %s",
                    run_id,
                    verdict["reason"],
                )
                return {
                    "available": False,
                    "voided": False,
                    "reason": verdict["reason"],
                    "run": _public_run(run),
                    "item": _serialize_item(item, p, None, False, repository),
                    "answer": None,
                }
            is_correct = verdict["correct"]
            outcome = "correct" if is_correct else "incorrect"
            delta = DELTA_CORRECT_HALF if is_correct else DELTA_WRONG_HALF
            grading_source = verdict["source"]
            grading_model = verdict["model"]
            score = 1 if is_correct else 0
            max_score = 1
            sub_text = cleaned
            grading_detail = {
                "mode": grading_source,
                "transcript": transcript,
                "image_ids": sub_images,
            }
        else:
            verdict = _evaluate_solution(run, p, a, effective_text)
            if not verdict["available"]:
                logging.getLogger("mathonline").warning(
                    "Survival solution grading unavailable for run %s: %s",
                    run_id,
                    verdict["reason"],
                )
                return {
                    "available": False,
                    "voided": False,
                    "reason": verdict["reason"],
                    "run": _public_run(run),
                    "item": _serialize_item(item, p, None, False, repository),
                    "answer": None,
                }
            outcome = verdict["outcome"]
            delta = verdict["delta"]
            grading_source = "ai"
            grading_model = verdict["model"]
            score = verdict["score"]
            max_score = verdict["max_score"]
            sub_text = cleaned
            grading_detail = {
                "mode": "ai",
                "points": verdict["points"],
                "transcript": transcript,
                "image_ids": sub_images,
            }

    ts = now()
    with atomic_store(repository) as tx:
        fresh_run = tx.get("survival_runs", id=run_id)
        fresh_item = tx.get("survival_run_items", id=item["id"])
        if (
            not fresh_run
            or fresh_run["status"] != "active"
            or fresh_run["current_index"] != seq
            or not fresh_item
            or fresh_item["status"] != "current"
        ):
            raise HTTPException(409, "当前题目已结算，请刷新后继续。")

        new_hp = max(0, min(fresh_run["max_hp_half"], fresh_run["hp_half"] + delta))
        fresh_item["status"] = "settled"
        fresh_item["outcome"] = outcome
        fresh_item["hp_delta_half"] = delta
        fresh_item["hp_after_half"] = new_hp
        fresh_item["submitted_text"] = sub_text
        fresh_item["submitted_options"] = sub_opts
        fresh_item["grading_source"] = grading_source
        fresh_item["grading_model"] = grading_model
        fresh_item["score"] = score
        fresh_item["max_score"] = max_score
        fresh_item["grading_detail"] = grading_detail
        fresh_item["settled_at"] = ts

        fresh_run["hp_half"] = new_hp
        fresh_run["settled_count"] = (fresh_run.get("settled_count") or 0) + 1
        if outcome == "correct":
            fresh_run["passed_count"] = (fresh_run.get("passed_count") or 0) + 1
        fresh_run["updated_at"] = ts
        if new_hp == 0:
            fresh_run["status"] = "finished"
            fresh_run["end_reason"] = "hp_zero"
            fresh_run["finished_at"] = ts

        tx.put("survival_run_items", fresh_item)
        tx.put("survival_runs", fresh_run)
        _sync_learning_records(tx, user["id"], p, outcome, sub_text, sub_images, ts)

    ans_payload = _serialize_answer(a, repository)
    return {
        "available": True,
        "voided": False,
        "reason": "",
        "run": _public_run(fresh_run),
        "item": _serialize_item(fresh_item, p, ans_payload, True, repository),
        "answer": ans_payload,
    }


def next_item(user, run_id, repository=None):
    repository = _repo(repository)
    run = repository.get("survival_runs", id=run_id)
    if not run:
        raise HTTPException(404, "挑战记录不存在。")
    if run["user_id"] != user["id"]:
        raise HTTPException(403, "无权操作他人的挑战。")
    if run["status"] != "active":
        raise HTTPException(409, "本轮挑战已结束。")
    if run["hp_half"] <= 0:
        raise HTTPException(409, "生命已归零，挑战已结束。")

    items = sorted(
        repository.list("survival_run_items", run_id=run_id),
        key=lambda r: r["seq"],
    )
    current = next((i for i in items if i["seq"] == run["current_index"]), None)
    if not current or current["status"] not in ("settled", "voided"):
        raise HTTPException(409, "请先完成当前题目的作答或结算。")

    pids = [i["problem_id"] for i in items if i["seq"] > run["current_index"]]
    problems_map = _load_problems_map(pids, repository)
    answers_map = _load_answers_map(pids, repository)
    nxt, nxt_problem = _advance_from_pending(
        run, items, problems_map, answers_map, repository
    )
    return {
        "run": _public_run(run),
        "current_item": _serialize_item(nxt, nxt_problem, None, False)
        if nxt
        else None,
    }


def abandon_run(user, run_id, repository=None):
    repository = _repo(repository)
    run = repository.get("survival_runs", id=run_id)
    if not run:
        raise HTTPException(404, "挑战记录不存在。")
    if run["user_id"] != user["id"]:
        raise HTTPException(403, "无权操作他人的挑战。")
    if run["status"] != "active":
        raise HTTPException(409, "本轮挑战已结束。")

    ts = now()
    with atomic_store(repository) as tx:
        fresh_run = tx.get("survival_runs", id=run_id)
        if not fresh_run or fresh_run["status"] != "active":
            raise HTTPException(409, "本轮挑战已结束。")
        fresh_run["status"] = "finished"
        fresh_run["end_reason"] = "abandoned"
        fresh_run["finished_at"] = ts
        fresh_run["updated_at"] = ts
        tx.put("survival_runs", fresh_run)
    return {"run": _public_run(fresh_run)}


def get_run_detail(user, run_id, repository=None):
    repository = _repo(repository)
    run = repository.get("survival_runs", id=run_id)
    if not run:
        raise HTTPException(404, "挑战记录不存在。")
    if run["user_id"] != user["id"]:
        raise HTTPException(403, "无权查看他人的挑战详情。")

    items = sorted(
        repository.list("survival_run_items", run_id=run_id),
        key=lambda r: r["seq"],
    )
    visible_items = [i for i in items if i["status"] != "pending"]
    pids = [i["problem_id"] for i in visible_items]
    problems_map = _load_problems_map(pids, repository)
    answers_map = _load_answers_map(
        [i["problem_id"] for i in visible_items if i["status"] == "settled"],
        repository,
    )

    serialized = []
    for item in visible_items:
        p = problems_map.get(item["problem_id"])
        include_answer = item["status"] == "settled"
        ans = (
            _serialize_answer(answers_map.get(item["problem_id"]), repository)
            if include_answer
            else None
        )
        serialized.append(_serialize_item(item, p, ans, include_answer, repository))

    eligible_ranked = (
        run["mode"] == "ranked"
        and run["status"] == "finished"
        and (run.get("settled_count") or 0) >= 1
        and run["rule_version"] == RULE_VERSION
    )
    return {
        "run": _public_run(run),
        "ranked_eligible": eligible_ranked,
        "items": serialized,
    }


def leaderboard(user=None, track_id="all-math", period="week", repository=None):
    repository = _repo(repository)
    track = TRACK_BY_ID.get(track_id)
    if not track:
        raise HTTPException(400, "无效的榜单赛道。")
    start_utc = _period_start_utc(period)

    rows = repository.list(
        "survival_runs",
        mode="ranked",
        track_id=track_id,
        rule_version=RULE_VERSION,
        status="finished",
    )
    best_per_user = {}
    for row in rows:
        if (row.get("settled_count") or 0) < 1:
            continue
        if start_utc is not None and _parse_iso(row.get("finished_at")) < start_utc:
            continue
        uid = row["user_id"]
        if uid not in best_per_user or _run_rank_key(row) < _run_rank_key(
            best_per_user[uid]
        ):
            best_per_user[uid] = row

    sorted_runs = sorted(best_per_user.values(), key=_run_rank_key)
    user_ids = [r["user_id"] for r in sorted_runs]
    profiles_map = {}
    if user_ids:
        with read_store(repository) as reader:
            if hasattr(reader, "prime"):
                reader.prime("profiles", user_ids)
                for uid in user_ids:
                    prof = reader.get("profiles", id=uid)
                    if prof:
                        profiles_map[uid] = prof
            else:
                for prof in reader.list("profiles"):
                    if prof["id"] in set(user_ids):
                        profiles_map[prof["id"]] = prof

    entries = []
    my_entry = None
    for idx, run in enumerate(sorted_runs):
        prof = profiles_map.get(run["user_id"])
        settled = run.get("settled_count") or 1
        passed = run.get("passed_count") or 0
        entry = {
            "rank": idx + 1,
            "user_id": run["user_id"],
            "nickname": prof["nickname"] if prof else "匿名同学",
            "avatar_url": avatar_url(prof),
            "passed_count": passed,
            "settled_count": settled,
            "accuracy": passed / settled,
            "hp": run["hp_half"] / 2.0,
            "max_hp": run["max_hp_half"] / 2.0,
            "end_reason": run.get("end_reason") or "",
            "finished_at": run.get("finished_at"),
            "is_me": bool(user and run["user_id"] == user["id"]),
        }
        if len(entries) < MAX_LEADERBOARD_ITEMS:
            entries.append(entry)
        if user and run["user_id"] == user["id"]:
            my_entry = entry

    return {
        "track": {
            "id": track["id"],
            "label": track["label"],
            "description": track["description"],
        },
        "period": period,
        "rule_version": RULE_VERSION,
        "total": len(sorted_runs),
        "items": entries,
        "my_entry": my_entry,
    }
