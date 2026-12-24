"""生存模式 v2 离线测试：全题型赛道、解答题三段结算、拍照转写复用、公共模型锁定与排行榜。"""

import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest

from backend import ai, auth, config, grading, main, survival, user_ai


def _seed_problem(
    db,
    pid,
    *,
    ptype="choice",
    tags=None,
    year=2025,
    question_text="题干内容",
    choice_options=None,
    correct_options=None,
    answer_text="2",
    status="published",
    version=1,
):
    opts = choice_options if choice_options is not None else (["A", "B", "C", "D"] if ptype == "choice" else [])
    c_opts = correct_options if correct_options is not None else (["A"] if ptype == "choice" else [])
    db.put(
        "problems",
        {
            "id": pid,
            "source_id": "test-source",
            "title": f"题目 {pid}",
            "type": ptype,
            "year": year,
            "group_name": "测试卷",
            "subject": "高等数学",
            "tags": tags if tags is not None else ["北交期末·概率论"],
            "difficulty": None,
            "status": status,
            "version": version,
            "grading_mode": "choice" if ptype == "choice" else "self_assessment",
            "question_images": [],
            "question_text": question_text,
            "knowledge_points": [],
            "knowledge_source": "",
            "choice_options": opts,
            "multiple": len(c_opts) > 1,
            "verified": True,
            "answer_verified": True,
            "manual_revision": False,
            "updated_at": auth.now(),
        },
    )
    db.put(
        "problem_answers",
        {
            "problem_id": pid,
            "images": [],
            "text": answer_text,
            "correct_options": c_opts,
            "provenance": "测试解析",
        },
    )


def _seed_prob_choices(db, count=12, prefix="prob-c", tags=None):
    for i in range(count):
        _seed_problem(
            db,
            f"{prefix}-{i}",
            ptype="choice",
            tags=tags or ["北交期末·概率论"],
            question_text=f"第 {i} 道选择题题干",
            correct_options=["A"],
            answer_text="选 A",
        )


def test_overview_tracks_and_custom_threshold(env):
    db = env["db"]
    _seed_prob_choices(db, 11, prefix="prob", tags=["北交期末·概率论"])
    _seed_prob_choices(db, 10, prefix="calc1", tags=["北交期末·微积分上"])
    _seed_prob_choices(db, 10, prefix="calc2", tags=["北交期末·微积分下"])
    _seed_problem(
        db,
        "sol-1",
        ptype="solution",
        tags=["北交期末·概率论"],
        question_text="解答题应进入全题型赛道",
        answer_text="解答过程",
    )
    _seed_problem(
        db,
        "empty-1",
        ptype="choice",
        tags=["北交期末·概率论"],
        question_text="   ",
        answer_text="无题干",
    )

    resp = env["one"].get("/api/v1/survival/overview")
    assert resp.status_code == 200
    data = resp.json()
    assert data["rule_version"] == "v2-all"
    assert "public_vision_available" in data
    track_ids = [t["id"] for t in data["tracks"]]
    assert track_ids == [
        "all-math",
        "kaoyan-1",
        "kaoyan-2",
        "kaoyan-3",
        "cmc-nonmath",
        "bjtu-calc-1",
        "bjtu-linear",
        "bjtu-prob",
    ]
    assert all("微积分下" not in t["label"] for t in data["tracks"])

    by_id = {t["id"]: t for t in data["tracks"]}
    assert by_id["bjtu-prob"]["choice_count"] == 11
    assert by_id["bjtu-prob"]["solution_count"] == 1
    assert by_id["bjtu-prob"]["total_count"] == 12
    assert by_id["bjtu-prob"]["needs_ai"] is True
    assert by_id["bjtu-prob"]["ready"] is True
    assert by_id["bjtu-calc-1"]["total_count"] == 10
    assert by_id["all-math"]["total_count"] == 32

    # 自由练习候选不足 10 题应拒绝开局
    too_few = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "custom", "filters": {"tag": "不存在标签"}},
    )
    assert too_few.status_code == 400


def test_hp_boundaries_no_repeat_and_exhaustion(env):
    db = env["db"]
    _seed_prob_choices(db, 10, prefix="p10", tags=["北交期末·概率论"])

    start = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "ranked", "track_id": "bjtu-prob"},
    )
    assert start.status_code == 200
    payload = start.json()
    run_id = payload["run"]["id"]
    assert payload["run"]["hp"] == 8.0
    assert payload["run"]["hp_half"] == 16
    assert payload["run"]["total_count"] == 10
    assert "answer" not in payload["current_item"]

    # 不能同时开启第二轮
    dup = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "ranked", "track_id": "bjtu-prob"},
    )
    assert dup.status_code == 409

    seen_pids = set()
    for seq in range(10):
        active = env["one"].get("/api/v1/survival/runs/active").json()
        item = active["current_item"]
        assert item["seq"] == seq
        assert item["problem_id"] not in seen_pids
        seen_pids.add(item["problem_id"])

        if seq < 4:
            res = env["one"].post(
                f"/api/v1/survival/runs/{run_id}/submit",
                json={"seq": seq, "selected_options": ["B"]},
            ).json()
            assert res["item"]["outcome"] == "incorrect"
            assert res["item"]["hp_delta"] == -1.0
        elif seq == 4:
            res = env["one"].post(
                f"/api/v1/survival/runs/{run_id}/submit",
                json={"seq": seq, "give_up": True},
            ).json()
            assert res["item"]["outcome"] == "give_up"
            assert res["item"]["hp_delta"] == -1.0
        else:
            res = env["one"].post(
                f"/api/v1/survival/runs/{run_id}/submit",
                json={"seq": seq, "selected_options": ["A"]},
            ).json()
            assert res["item"]["outcome"] == "correct"
            assert res["item"]["hp_delta"] == 0.5
        assert res["answer"]["correct_options"] == ["A"]

        nxt = env["one"].post(f"/api/v1/survival/runs/{run_id}/next").json()
        if seq < 9:
            assert nxt["run"]["status"] == "active"
            assert nxt["current_item"]["seq"] == seq + 1
        else:
            assert nxt["run"]["status"] == "finished"
            assert nxt["run"]["end_reason"] == "exhausted"
            assert nxt["run"]["passed_count"] == 5
            assert nxt["run"]["settled_count"] == 10
            assert nxt["run"]["hp"] == 5.5
            assert nxt["current_item"] is None

    # 校验生命上限 10.0 封顶与归零立即结束
    _seed_prob_choices(db, 2, prefix="p2", tags=["北交期末·概率论"])
    cap_run = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "ranked", "track_id": "bjtu-prob"},
    ).json()
    cid = cap_run["run"]["id"]
    for seq in range(6):
        res = env["one"].post(
            f"/api/v1/survival/runs/{cid}/submit",
            json={"seq": seq, "selected_options": ["A"]},
        ).json()
        expected = min(10.0, 8.0 + 0.5 * (seq + 1))
        assert res["run"]["hp"] == expected
        env["one"].post(f"/api/v1/survival/runs/{cid}/next")
    abandoned = env["one"].post(f"/api/v1/survival/runs/{cid}/abandon").json()
    assert abandoned["run"]["status"] == "finished"
    assert abandoned["run"]["end_reason"] == "abandoned"

    # 连续 8 次答错或不会，生命归零立即结束
    zero_run = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "ranked", "track_id": "bjtu-prob"},
    ).json()
    zid = zero_run["run"]["id"]
    for seq in range(8):
        res = env["one"].post(
            f"/api/v1/survival/runs/{zid}/submit",
            json={"seq": seq, "selected_options": ["B"]},
        ).json()
        if seq < 7:
            assert res["run"]["status"] == "active"
            env["one"].post(f"/api/v1/survival/runs/{zid}/next")
        else:
            assert res["run"]["hp"] == 0.0
            assert res["run"]["status"] == "finished"
            assert res["run"]["end_reason"] == "hp_zero"
    assert env["one"].post(f"/api/v1/survival/runs/{zid}/next").status_code == 409


def test_blank_algorithm_public_model_lock_and_ai_fallback(env, monkeypatch):
    db = env["db"]
    # 4 道纯数值填空（算法直接可判）+ 6 道表达式填空（需模型兜底）
    for i in range(4):
        _seed_problem(
            db,
            f"blank-num-{i}",
            ptype="blank",
            tags=["全国大学生数学竞赛·非数"],
            question_text=f"数值计算 {i}",
            answer_text="0.5",
        )
    for i in range(6):
        _seed_problem(
            db,
            f"blank-sym-{i}",
            ptype="blank",
            tags=["全国大学生数学竞赛·非数"],
            question_text=f"符号表达 {i}",
            answer_text="x=2",
        )

    # 公共 AI 未开启时，含填空的计榜赛道不能开局
    blocked = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "ranked", "track_id": "cmc-nonmath"},
    )
    assert blocked.status_code == 503

    monkeypatch.setattr(config, "AI_ENABLED", True)
    monkeypatch.setattr(config, "AI_ALLOW_SERVER_KEY", True)
    monkeypatch.setattr(config, "AI_BASE_URL", "https://public.invalid/v1")
    monkeypatch.setattr(config, "AI_API_KEY", "public-secret-key")
    monkeypatch.setattr(config, "AI_MODEL", "public-grader-v1")
    monkeypatch.setattr(config, "AI_KEY_SECRET", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")

    # 给用户 one 配置个人模型密钥，验证计榜强制锁公共模型，自由练习走个人模型
    one_row = db.get("profiles", email="one@test.local")
    user_ai.save(
        one_row["id"],
        "sk-personal-key-1234",
        {"provider": "deepseek", "model": "deepseek-chat", "vision_model": ""},
    )

    calls = []
    fail_mode = {"fail": False}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(
            {
                "url": url,
                "auth": (headers or {}).get("Authorization", ""),
                "model": (json or {}).get("model", ""),
            }
        )
        if fail_mode["fail"]:
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"result":"correct"}'}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_post)

    ranked = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "ranked", "track_id": "cmc-nonmath"},
    ).json()
    rid = ranked["run"]["id"]

    for seq in range(10):
        cur = env["one"].get("/api/v1/survival/runs/active").json()["current_item"]
        if cur["problem_id"].startswith("blank-num-"):
            before = len(calls)
            res = env["one"].post(
                f"/api/v1/survival/runs/{rid}/submit",
                json={"seq": seq, "text": "1/2"},
            ).json()
            assert len(calls) == before
            assert res["item"]["grading_source"] == "algorithm"
            assert res["item"]["outcome"] == "correct"
        else:
            # 先模拟一次 AI 失败：不扣血、不解锁答案、允许重试
            fail_mode["fail"] = True
            failed = env["one"].post(
                f"/api/v1/survival/runs/{rid}/submit",
                json={"seq": seq, "text": "2"},
            ).json()
            assert failed["available"] is False
            assert failed["answer"] is None
            assert failed["run"]["settled_count"] == seq
            assert db.get("answer_access", user_id=one_row["id"], problem_id=cur["problem_id"]) is None

            fail_mode["fail"] = False
            ok = env["one"].post(
                f"/api/v1/survival/runs/{rid}/submit",
                json={"seq": seq, "text": "2"},
            ).json()
            assert ok["available"] is True
            assert ok["item"]["grading_source"] == "ai"
            assert ok["item"]["grading_model"] == "public-grader-v1"
            assert calls[-1]["auth"] == "Bearer public-secret-key"
            assert calls[-1]["model"] == "public-grader-v1"
        env["one"].post(f"/api/v1/survival/runs/{rid}/next")

    # 自由练习走用户个人模型
    custom = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "custom", "filters": {"tag": "全国大学生数学竞赛·非数"}},
    ).json()
    cid = custom["run"]["id"]
    for seq in range(10):
        cur = env["one"].get("/api/v1/survival/runs/active").json()["current_item"]
        if cur["problem_id"].startswith("blank-sym-"):
            res = env["one"].post(
                f"/api/v1/survival/runs/{cid}/submit",
                json={"seq": seq, "text": "2"},
            ).json()
            assert res["item"]["grading_model"] == "deepseek-chat"
            assert calls[-1]["auth"] == "Bearer sk-personal-key-1234"
            assert calls[-1]["model"] == "deepseek-chat"
            break
        env["one"].post(
            f"/api/v1/survival/runs/{cid}/submit",
            json={"seq": seq, "text": "1/2"},
        )
        env["one"].post(f"/api/v1/survival/runs/{cid}/next")


def test_voided_problem_and_idempotent_submit(env):
    db = env["db"]
    _seed_prob_choices(db, 10, prefix="vp", tags=["北交期末·概率论"])

    run = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "ranked", "track_id": "bjtu-prob"},
    ).json()
    rid = run["run"]["id"]
    first = run["current_item"]

    # 题目版本在作答前发生变更，提交应自动作废不扣血
    p = db.get("problems", id=first["problem_id"])
    p["version"] = 2
    db.put("problems", p)

    res = env["one"].post(
        f"/api/v1/survival/runs/{rid}/submit",
        json={"seq": 0, "selected_options": ["B"]},
    ).json()
    assert res["voided"] is True
    assert res["run"]["hp"] == 8.0
    assert res["run"]["voided_count"] == 1
    assert res["run"]["settled_count"] == 0

    nxt = env["one"].post(f"/api/v1/survival/runs/{rid}/next").json()
    assert nxt["current_item"]["seq"] == 1

    # 正常结算后重复提交同一 seq 应返回 409
    ok = env["one"].post(
        f"/api/v1/survival/runs/{rid}/submit",
        json={"seq": 1, "selected_options": ["A"]},
    )
    assert ok.status_code == 200
    dup = env["one"].post(
        f"/api/v1/survival/runs/{rid}/submit",
        json={"seq": 1, "selected_options": ["B"]},
    )
    assert dup.status_code == 409


def test_learning_sync_and_no_daily_checkin(env):
    db = env["db"]
    _seed_prob_choices(db, 10, prefix="ls", tags=["北交期末·概率论"])
    one_row = db.get("profiles", email="one@test.local")

    # 预先给其中一题建每日一题任务、以及给一题建已掌握错题
    today_str = auth.now()[:10]
    run = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "ranked", "track_id": "bjtu-prob"},
    ).json()
    rid = run["run"]["id"]
    p0 = run["current_item"]["problem_id"]
    db.put(
        "daily_assignments",
        {
            "id": f"{one_row['id']}:{today_str}",
            "user_id": one_row["id"],
            "local_date": today_str,
            "problem_id": p0,
            "filters": {},
            "completed_at": None,
        },
    )

    # 第 0 题答对：不触发每日打卡，授予题解资格，不进错题本
    r0 = env["one"].post(
        f"/api/v1/survival/runs/{rid}/submit",
        json={"seq": 0, "selected_options": ["A"]},
    ).json()
    assert r0["item"]["outcome"] == "correct"
    daily = db.get("daily_assignments", id=f"{one_row['id']}:{today_str}")
    assert daily["completed_at"] is None
    prog0 = db.get("user_problem_progress", user_id=one_row["id"], problem_id=p0)
    assert prog0["ever_correct"] is True
    assert prog0["correct_version"] == 1
    assert db.get("user_mistakes", user_id=one_row["id"], problem_id=p0) is None

    # 第 1 题答错：加入错题本
    p1 = env["one"].post(f"/api/v1/survival/runs/{rid}/next").json()["current_item"]["problem_id"]
    env["one"].post(
        f"/api/v1/survival/runs/{rid}/submit",
        json={"seq": 1, "selected_options": ["B"]},
    )
    m1 = db.get("user_mistakes", user_id=one_row["id"], problem_id=p1)
    assert m1 is not None and m1["active"] is True

    # 第 2 题点“不会”：解锁答案并加入错题本
    p2 = env["one"].post(f"/api/v1/survival/runs/{rid}/next").json()["current_item"]["problem_id"]
    env["one"].post(
        f"/api/v1/survival/runs/{rid}/submit",
        json={"seq": 2, "give_up": True},
    )
    assert db.get("answer_access", user_id=one_row["id"], problem_id=p2) is not None
    m2 = db.get("user_mistakes", user_id=one_row["id"], problem_id=p2)
    assert m2 is not None and m2["active"] is True


def test_leaderboard_periods_tiebreakers_dedup_and_privacy(env, monkeypatch):
    db = env["db"]
    u1 = db.get("profiles", email="one@test.local")["id"]
    u2 = db.get("profiles", email="two@test.local")["id"]
    adm = db.get("profiles", email="admin@test.local")["id"]

    # 固定北京时间 2026-12-14 15:00（周一，UTC 07:00）
    fixed_utc = datetime(2026, 12, 14, 7, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(
        survival,
        "_period_start_utc",
        lambda period, reference_utc=None: survival._period_start_utc.__wrapped__(period, fixed_utc)
        if hasattr(survival._period_start_utc, "__wrapped__")
        else (
            None
            if period == "all"
            else (
                datetime(2026, 12, 13, 16, 0, tzinfo=timezone.utc)
                if period == "week"
                else datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc)
            )
        ),
    )

    def add_run(user_id, passed, settled, hp_half, finished_utc, *, mode="ranked", rule="v2-all"):
        db.put(
            "survival_runs",
            {
                "id": str(uuid4()),
                "user_id": user_id,
                "mode": mode,
                "track_id": "bjtu-prob" if mode == "ranked" else "",
                "track_label": "北交期末·概率论",
                "filters": {},
                "rule_version": rule,
                "grading_model": "",
                "status": "finished",
                "end_reason": "abandoned",
                "hp_half": hp_half,
                "max_hp_half": 20,
                "current_index": settled,
                "total_count": 20,
                "passed_count": passed,
                "settled_count": settled,
                "voided_count": 0,
                "started_at": finished_utc.isoformat(),
                "finished_at": finished_utc.isoformat(),
                "updated_at": finished_utc.isoformat(),
            },
        )

    # 周内：u1 同分两轮（取最优：10/10 > 10/12）；u2 10/10 但 hp 更低；adm 12/15
    add_run(u1, 10, 12, 14, fixed_utc - timedelta(hours=1))
    add_run(u1, 10, 10, 18, fixed_utc - timedelta(hours=2))
    add_run(u2, 10, 10, 16, fixed_utc - timedelta(hours=3))
    add_run(adm, 12, 15, 10, fixed_utc - timedelta(hours=4))
    # 干扰项：自由练习、0题放弃、旧规则版本、上周（月内）、上月（总榜）
    add_run(u2, 99, 99, 20, fixed_utc, mode="custom")
    add_run(u2, 0, 0, 16, fixed_utc)
    add_run(u2, 50, 50, 20, fixed_utc, rule="v0-old")
    add_run(u2, 20, 20, 20, datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc))
    add_run(u1, 30, 30, 20, datetime(2026, 11, 20, 10, 0, tzinfo=timezone.utc))

    week = env["one"].get("/api/v1/survival/leaderboard?track_id=bjtu-prob&period=week").json()
    assert [e["user_id"] for e in week["items"]] == [adm, u1, u2]
    assert week["my_entry"]["rank"] == 2
    assert all("email" not in e for e in week["items"])

    month = env["one"].get("/api/v1/survival/leaderboard?track_id=bjtu-prob&period=month").json()
    assert [e["user_id"] for e in month["items"]] == [u2, adm, u1]
    assert month["items"][0]["passed_count"] == 20

    all_time = env["one"].get("/api/v1/survival/leaderboard?track_id=bjtu-prob&period=all").json()
    assert [e["user_id"] for e in all_time["items"]] == [u1, u2, adm]
    assert all_time["items"][0]["passed_count"] == 30


def test_cross_user_isolation(env):
    db = env["db"]
    _seed_prob_choices(db, 10, prefix="iso", tags=["北交期末·概率论"])

    rid = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "ranked", "track_id": "bjtu-prob"},
    ).json()["run"]["id"]

    assert env["two"].get(f"/api/v1/survival/runs/{rid}").status_code == 403
    assert (
        env["two"].post(
            f"/api/v1/survival/runs/{rid}/submit",
            json={"seq": 0, "selected_options": ["A"]},
        ).status_code
        == 403
    )
    assert env["two"].post(f"/api/v1/survival/runs/{rid}/next").status_code == 403
    assert env["two"].post(f"/api/v1/survival/runs/{rid}/abandon").status_code == 403


def test_solution_three_tier_settlement_and_vision_transcription(env, monkeypatch):
    db = env["db"]
    monkeypatch.setattr(grading, "store", db)
    monkeypatch.setattr(config, "AI_ENABLED", True)
    monkeypatch.setattr(config, "AI_ALLOW_SERVER_KEY", True)
    monkeypatch.setattr(config, "AI_BASE_URL", "https://public.invalid/v1")
    monkeypatch.setattr(config, "AI_API_KEY", "public-text-key")
    monkeypatch.setattr(config, "AI_MODEL", "public-text-model")
    monkeypatch.setattr(config, "AI_VISION_BASE_URL", "https://public-vision.invalid/v1")
    monkeypatch.setattr(config, "AI_VISION_API_KEY", "public-vision-key")
    monkeypatch.setattr(config, "AI_VISION_MODEL", "public-vision-model")
    monkeypatch.setattr(
        config,
        "AI_KEY_SECRET",
        "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
    )

    for i in range(10):
        _seed_problem(
            db,
            f"sol-calc-{i}",
            ptype="solution",
            tags=["北交期末·微积分上"],
            question_text=f"求极限 {i}",
            answer_text="解：步骤1；步骤2；步骤3；步骤4，答案为 1。",
        )

    one_row = db.get("profiles", email="one@test.local")
    user_ai.save(
        one_row["id"],
        "sk-personal-key-9999",
        {
            "provider": "openai",
            "model": "personal-text-model",
            "vision_model": "personal-vision-model",
        },
    )

    upload = env["one"].post(
        "/api/v1/uploads",
        data={"purpose": "submission"},
        files={"file": ("handwriting.png", env["raw"], "image/png")},
    )
    assert upload.status_code == 200
    sub_img_id = upload.json()["id"]

    mode = {"hits": 4, "vision_fail": False, "grade_fail": False}
    vision_calls = []
    text_calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        auth_header = (headers or {}).get("Authorization", "")
        model = (json or {}).get("model", "")
        content = (json or {}).get("messages", [{}])[-1].get("content", "")
        if isinstance(content, list):
            vision_calls.append({"url": url, "auth": auth_header, "model": model})
            if mode["vision_fail"]:
                raise httpx.ReadTimeout("vision timeout")
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "解：由洛必达法则得结果为 1。"}}]},
            )
        text_calls.append({"url": url, "auth": auth_header, "model": model})
        if mode["grade_fail"]:
            raise httpx.ReadTimeout("grade timeout")
        if "得分点列表：" in str(content):
            pts = [
                {"id": idx, "hit": idx <= mode["hits"], "note": f"点{idx}说明"}
                for idx in range(1, 5)
            ]
            import json as _json

            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": _json.dumps({"points": pts})}}]},
            )
        import json as _json

        rubric = {"points": [f"步骤{idx}" for idx in range(1, 5)]}
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": _json.dumps(rubric)}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_post)

    # 开始计榜挑战（锁定公共视觉 + 公共文本模型）
    ranked = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "ranked", "track_id": "bjtu-calc-1"},
    ).json()
    rid = ranked["run"]["id"]
    assert ranked["run"]["rule_version"] == "v2-all"

    # 1. 视觉转写失败 -> available=False，不扣血，不解锁答案
    p0 = ranked["current_item"]["problem_id"]
    mode["vision_fail"] = True
    vfail = env["one"].post(
        f"/api/v1/survival/runs/{rid}/submit",
        json={"seq": 0, "image_ids": [sub_img_id]},
    ).json()
    assert vfail["available"] is False
    assert vfail["run"]["hp"] == 8.0
    assert vfail["answer"] is None
    assert db.get("user_problem_progress", user_id=one_row["id"], problem_id=p0) is None

    # 2. 判分失败 -> available=False，不扣血，不解锁答案
    mode["vision_fail"] = False
    mode["grade_fail"] = True
    gfail = env["one"].post(
        f"/api/v1/survival/runs/{rid}/submit",
        json={"seq": 0, "image_ids": [sub_img_id]},
    ).json()
    assert gfail["available"] is False
    assert gfail["run"]["hp"] == 8.0
    assert gfail["answer"] is None

    # 3. 纯图片重交全命中（4/4）-> +1.0，计通过，走公共视觉与公共文本模型
    mode["grade_fail"] = False
    mode["hits"] = 4
    ok = env["one"].post(
        f"/api/v1/survival/runs/{rid}/submit",
        json={"seq": 0, "image_ids": [sub_img_id]},
    ).json()
    assert ok["available"] is True
    assert ok["item"]["outcome"] == "correct"
    assert ok["item"]["hp_delta"] == 1.0
    assert ok["item"]["score"] == 4
    assert ok["item"]["max_score"] == 4
    assert ok["run"]["hp"] == 9.0
    assert ok["run"]["passed_count"] == 1
    assert ok["item"]["grading_detail"]["transcript"] == "解：由洛必达法则得结果为 1。"
    assert len(ok["item"]["grading_detail"]["points"]) == 4
    assert [img["id"] for img in ok["item"]["submitted_images"]] == [sub_img_id]
    assert vision_calls[-1]["auth"] == "Bearer public-vision-key"
    assert vision_calls[-1]["model"] == "public-vision-model"
    assert text_calls[-1]["auth"] == "Bearer public-text-key"
    assert text_calls[-1]["model"] == "public-text-model"
    assert db.get("user_mistakes", user_id=one_row["id"], problem_id=p0) is None
    assert db.get("user_problem_progress", user_id=one_row["id"], problem_id=p0)["correct_version"] == 1

    # 4. 部分命中（3/4 = 75%）-> partial，0 保血，不计通过，入错题本
    p1 = env["one"].post(f"/api/v1/survival/runs/{rid}/next").json()["current_item"]["problem_id"]
    mode["hits"] = 3
    partial = env["one"].post(
        f"/api/v1/survival/runs/{rid}/submit",
        json={"seq": 1, "text": "写出了大部分步骤"},
    ).json()
    assert partial["item"]["outcome"] == "partial"
    assert partial["item"]["hp_delta"] == 0.0
    assert partial["run"]["hp"] == 9.0
    assert partial["run"]["passed_count"] == 1
    assert partial["run"]["settled_count"] == 2
    assert db.get("user_mistakes", user_id=one_row["id"], problem_id=p1)["active"] is True

    # 5. 低分未通过（1/4 = 25%）-> incorrect，-1.0，入错题本
    p2 = env["one"].post(f"/api/v1/survival/runs/{rid}/next").json()["current_item"]["problem_id"]
    mode["hits"] = 1
    miss = env["one"].post(
        f"/api/v1/survival/runs/{rid}/submit",
        json={"seq": 2, "text": "乱写"},
    ).json()
    assert miss["item"]["outcome"] == "incorrect"
    assert miss["item"]["hp_delta"] == -1.0
    assert miss["run"]["hp"] == 8.0
    assert db.get("user_mistakes", user_id=one_row["id"], problem_id=p2)["active"] is True

    # 6. 主动结束计榜局，开启自由练习验证个人视觉与文本模型生效
    env["one"].post(f"/api/v1/survival/runs/{rid}/abandon")
    custom = env["one"].post(
        "/api/v1/survival/runs",
        json={"mode": "custom", "filters": {"tag": "北交期末·微积分上", "type": "solution"}},
    ).json()
    cid = custom["run"]["id"]
    mode["hits"] = 4
    cres = env["one"].post(
        f"/api/v1/survival/runs/{cid}/submit",
        json={"seq": 0, "image_ids": [sub_img_id]},
    ).json()
    assert cres["available"] is True
    assert cres["item"]["grading_model"] == "personal-text-model"
    assert vision_calls[-1]["auth"] == "Bearer sk-personal-key-9999"
    assert vision_calls[-1]["model"] == "personal-vision-model"
    assert text_calls[-1]["auth"] == "Bearer sk-personal-key-9999"
    assert text_calls[-1]["model"] == "personal-text-model"
