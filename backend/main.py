import hashlib
import io
import logging
import re
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import (
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field, SecretStr, StrictInt, ValidationError, field_validator

from . import (
    ai,
    analysis,
    config,
    english,
    grading,
    mockexam,
    outreach,
    question_gen,
    survival,
    topics,
    user_ai,
    variants,
    vision,
)
from .auth import (
    auth_request,
    avatar_url,
    current_user,
    login_local,
    now,
    profile_for_remote,
    public_user,
    register_local,
    require_admin,
    session_cookies,
)
from .domain import (
    apply_progress,
    assign_daily,
    choose,
    filtered,
    problem_or_404,
    progress,
    today,
    visible,
)
from .models import ProblemRecord
from .store import atomic_store, read_store, store

app = FastAPI(title="来学数学 API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.middleware("http")
async def same_origin(request, call_next):
    path = request.scope["path"]
    if path.startswith("/api/v1/") and path.endswith("/"):
        request.scope["path"] = path.removesuffix("/")

    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin")
        if origin and origin.rstrip("/") not in config.ORIGINS:
            return JSONResponse({"detail": "请求来源不被允许。"}, status_code=403)
        if request.url.path.startswith("/api/v1/"):
            from .rate_limit import allow

            # A shared database counter works across serverless instances.
            session = request.cookies.get("math_session", "")
            identity = (
                "auth:" + str(request.client.host)
                if "/auth/" in request.url.path
                else "write:" + (session or str(request.client.host))
            )
            if not allow(identity, 20 if "/auth/" in request.url.path else 90):
                return JSONResponse(
                    {"detail": "操作过于频繁，请稍后再试。"},
                    status_code=429,
                    headers={"Retry-After": "60"},
                )
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api/"):
        # Only default to no-store; public avatars opt into browser caching.
        if not response.headers.get("Cache-Control"):
            response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(httpx.HTTPError)
async def upstream_error(request, exc):
    logging.getLogger("mathonline").error(
        "Upstream operation failed: %s", type(exc).__name__
    )
    return JSONResponse({"detail": "云端服务暂不可用，请稍后重试。"}, status_code=503)


VALIDATION_FIELD_LABELS = {
    "difficulty": "难度",
    "email": "邮箱",
    "image_ids": "作答图片",
    "kind": "反馈类型",
    "knowledge": "知识点",
    "page": "页码",
    "page_size": "每页题数",
    "pageSize": "每页题数",
    "password": "密码",
    "q": "关键词",
    "result": "结果",
    "tag": "标签",
    "type": "题型",
    "year": "年份",
}


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, exc: RequestValidationError):
    location = exc.errors()[0]["loc"]
    label = VALIDATION_FIELD_LABELS.get(location[1]) if len(location) > 1 else None
    detail = f"请检查{label}参数。" if label else "请检查请求参数。"
    return JSONResponse({"detail": detail}, status_code=422)


class AuthInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(default="", max_length=128)
    nickname: str = Field(default="同学", min_length=1, max_length=30)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("邮箱格式不正确")
        return value


class FeedbackInput(BaseModel):
    kind: Literal["incomplete", "answer_mismatch", "other"]
    detail: str = Field(default="", max_length=2000)
    problem_version: int = Field(ge=1)


class FeedbackReview(BaseModel):
    status: Literal["resolved", "dismissed"]
    review_note: str = Field(default="", max_length=1000)


class Submission(BaseModel):
    text: str = Field(default="", max_length=20000)
    image_ids: list[str] = Field(default_factory=list, max_length=5)
    options: list[str] = Field(default_factory=list, max_length=20)
    problem_version: int = Field(ge=1)


class Assessment(BaseModel):
    result: Literal["correct", "incorrect"]
    revision: int = Field(ge=1)


class GradingInput(BaseModel):
    problem_version: int = Field(ge=1)
    revision: int = Field(ge=1)


class Content(BaseModel):
    body: str = Field(default="", max_length=20000)
    image_ids: list[str] = Field(default_factory=list, max_length=5)
    version: int | None = None


class ExamAnswers(BaseModel):
    answers: dict[str, list[str]] = Field(default_factory=dict)
    revision: int | None = Field(default=None, ge=1)

    @field_validator("answers")
    @classmethod
    def bound_answers(cls, value):
        if len(value) > 80:
            raise ValueError("答案数量超出限制")
        if sum(len("".join(v)) for v in value.values()) > 60000:
            raise ValueError("答案过长")
        return value


class SurvivalStartInput(BaseModel):
    mode: Literal["ranked", "custom"]
    track_id: str = Field(default="", max_length=60)
    filters: dict = Field(default_factory=dict)


class SurvivalSubmitInput(BaseModel):
    seq: int = Field(ge=0)
    selected_options: list[str] = Field(default_factory=list, max_length=20)
    text: str = Field(default="", max_length=20000)
    image_ids: list[str] = Field(default_factory=list, max_length=5)
    give_up: bool = False


class Decision(BaseModel):
    status: Literal["approved", "hidden"]
    reason: str = Field(default="", max_length=500)
    version: int | None = None


def asset_info(aid, repository=None, strict=True):
    repository = repository or store
    asset = repository.get("media_assets", id=aid)
    if not asset:
        if not strict:
            return None
        raise HTTPException(400, "图片不存在，请重新上传。")
    return {
        "id": aid,
        "url": getattr(repository, "image_urls", {}).get(aid, f"/api/v1/media/{aid}"),
        "width": asset["width"],
        "height": asset["height"],
    }


def images_info(ids, repository=None, strict=True):
    result = []
    for aid in ids:
        info = asset_info(aid, repository, strict)
        if info:
            result.append(info)
    return result


def ai_grading(user, pid, state, repository=None):
    """Latest AI snapshot for one problem, shaped like the frontend AiGrading."""
    repository = repository or store
    row = repository.get("problem_grading", user_id=user["id"], problem_id=pid)
    if (
        not row
        or row.get("problem_version") != state["problem_version"]
        or row.get("submission_revision") != state["revision"]
    ):
        return None
    return {
        "result": row["result"],
        "score": row["score"],
        "max_score": row["max_score"],
        "points": row.get("points") or [],
        "model": row.get("model") or "",
        "transcript": row.get("transcript") or "",
        "created_at": row["created_at"],
    }


def grading_fallback(p, user, reason):
    """AI 判分不可用时的降级响应：200 + available=false，前端据此停在待自检。"""
    return {
        "available": False,
        "reason": reason,
        "problem": public_problem(p, user),
    }


def public_problem(p, user=None, repository=None):
    repository = repository or store
    result = dict(p)
    result.pop("difficulty", None)
    result.pop("knowledge_source", None)
    result.setdefault("question_text", "")
    # Public pages are text-first; a missing legacy screenshot must not break
    # the text question. Admin listing keeps strict=True to surface the issue.
    result["knowledge_points"] = topics.resolve(
        p.get("knowledge_points") or [], p.get("subject")
    )
    result["question_images"] = images_info(
        p["question_images"], repository, strict=False
    )
    state = progress(user, p["id"], repository)
    if state:
        state["outdated"] = state["problem_version"] != p["version"]
        state["can_publish"] = state["correct_version"] == p["version"]
        state["images"] = images_info(state["image_ids"], repository, strict=False)
        state["ai_grading"] = ai_grading(user, p["id"], state, repository)
    result["progress"] = state
    result["answer_unlocked"] = bool(
        state
        or (
            user
            and repository.get("answer_access", user_id=user["id"], problem_id=p["id"])
        )
    )
    result["liked"] = bool(
        user and repository.get("likes", id=user["id"] + ":problem:" + p["id"])
    )
    result["source"] = repository.get("problem_sources", id=p["source_id"])
    return result


def validate_images(ids, user, purpose):
    if len(set(ids)) != len(ids):
        raise HTTPException(400, "图片不可重复。")
    for aid in ids:
        asset = store.get("media_assets", id=aid)
        if not asset or asset["owner_id"] != user["id"] or asset["purpose"] != purpose:
            raise HTTPException(403, "图片不属于本次内容或当前用户。")


def filters_for(request):
    return {
        k: request.query_params[k]
        for k in ("year", "type", "tag", "knowledge", "q")
        if request.query_params.get(k)
    }


def notify(user_id, actor, target, event, event_id, repository=None):
    repository = repository or store
    if user_id == actor:
        return
    if not repository.get("notifications", id=event_id):
        repository.put(
            "notifications",
            {
                "id": event_id,
                "user_id": user_id,
                "actor_id": actor,
                "target_id": target,
                "event": event,
                "is_read": False,
                "created_at": now(),
            },
        )


@app.get("/api/v1/health")
def health():
    return {
        "ok": True,
        "mode": config.MODE,
        "draft_preview": config.PREVIEW,
        "date": today(),
    }


def knowledge_summary(rows):
    """Count tagged problems per knowledge point for the public filter."""
    counts = {}
    for row in rows:
        for code in row.get("knowledge_points") or []:
            if topics.knows(code):
                counts[code] = counts.get(code, 0) + 1
    return [
        {**item, "count": counts.get(item["code"], 0)}
        for item in topics.catalog()
    ]


@app.get("/api/v1/catalog")
def catalog():
    if hasattr(store, "catalog"):
        return store.catalog()
    rows = filtered({})
    return {
        "total": len(rows),
        "years": sorted({p["year"] for p in rows}, reverse=True),
        "tags": sorted({t for p in rows for t in p["tags"]}),
        "knowledge": knowledge_summary(rows),
        "counts": {
            t: sum(p["type"] == t for p in rows)
            for t in ("blank", "solution", "choice")
        },
    }


@app.post("/api/v1/auth/register")
def register(body: AuthInput, response: Response):
    if len(body.password) < 8:
        raise HTTPException(400, "密码至少 8 位。")
    if config.MODE == "local":
        register_local(body.email, body.password, body.nickname.strip() or "同学")
        return {
            "user": public_user(login_local(body.email, body.password, response)),
            "verification_required": False,
        }
    data = auth_request(
        "POST",
        "signup",
        json={
            "email": body.email,
            "password": body.password,
            "data": {"nickname": body.nickname},
        },
    )
    if data.get("access_token"):
        session_cookies(response, data["access_token"], data["refresh_token"])
        return {
            "user": public_user(profile_for_remote(data["user"])),
            "verification_required": False,
        }
    return {"user": None, "verification_required": True}


@app.post("/api/v1/auth/login")
def login(body: AuthInput, response: Response):
    if config.MODE == "local":
        return {"user": public_user(login_local(body.email, body.password, response))}
    data = auth_request(
        "POST",
        "token?grant_type=password",
        json={"email": body.email, "password": body.password},
    )
    session_cookies(response, data["access_token"], data["refresh_token"])
    return {"user": public_user(profile_for_remote(data["user"]))}


@app.post("/api/v1/auth/refresh")
def refresh(request: Request, response: Response):
    token = request.cookies.get("math_refresh")
    if config.MODE != "supabase" or not token:
        raise HTTPException(401, "请重新登录。")
    data = auth_request(
        "POST", "token?grant_type=refresh_token", json={"refresh_token": token}
    )
    session_cookies(response, data["access_token"], data["refresh_token"])
    return {"user": public_user(profile_for_remote(data["user"]))}


@app.post("/api/v1/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get("math_session")
    if token:
        if config.MODE == "local":
            store.delete(
                "local_sessions", token_hash=hashlib.sha256(token.encode()).hexdigest()
            )
        else:
            try:
                auth_request(
                    "POST", "logout", headers={"Authorization": "Bearer " + token}
                )
            except HTTPException:
                pass
    response.delete_cookie("math_session", path="/")
    response.delete_cookie("math_refresh", path="/api/v1/auth")
    return {"ok": True}


@app.post("/api/v1/auth/reset")
def reset(body: AuthInput):
    if config.MODE == "local":
        raise HTTPException(
            400, "本地试用未接入邮件服务，接入 Supabase 后可通过邮箱重置密码。"
        )
    auth_request(
        "POST",
        "recover",
        json={
            "email": body.email,
            "redirect_to": config.ORIGINS[0] + "/auth?mode=recovery",
        },
    )
    return {"ok": True}


@app.post("/api/v1/auth/session")
def callback(body: dict, response: Response):
    if config.MODE != "supabase":
        raise HTTPException(400, "当前未启用云端认证。")
    token = str(body.get("access_token", ""))
    refresh = str(body.get("refresh_token", ""))
    if not token or not refresh:
        raise HTTPException(400, "认证链接不完整。")
    user = auth_request("GET", "user", headers={"Authorization": "Bearer " + token})
    session_cookies(response, token, refresh)
    return {"user": public_user(profile_for_remote(user))}


@app.patch("/api/v1/auth/password")
def change_password(body: dict, request: Request):
    current_user(request)
    password = str(body.get("password", ""))
    if not 8 <= len(password) <= 128:
        raise HTTPException(400, "密码需要 8 至 128 位。")
    if config.MODE != "supabase":
        raise HTTPException(400, "本地模式不支持邮件重置。")
    auth_request(
        "PUT",
        "user",
        headers={"Authorization": "Bearer " + request.cookies.get("math_session", "")},
        json={"password": password},
    )
    return {"ok": True}


def missing_mistake_table(exc):
    if exc.response.status_code not in (400, 404):
        return False
    try:
        return exc.response.json().get("code") in ("PGRST205", "42P01")
    except (ValueError, AttributeError):
        return False


def mistake_rows(user, states=None):
    try:
        return store.list("user_mistakes", user_id=user["id"], active=True)
    except httpx.HTTPStatusError as exc:
        if not missing_mistake_table(exc):
            raise
    # Rolling deployment: keep reads available until the new migration is applied.
    states = (
        states
        if states is not None
        else store.list("user_problem_progress", user_id=user["id"])
    )
    rows = {
        p["problem_id"]: {"problem_id": p["problem_id"], "updated_at": p["last_at"]}
        for p in states
        if p["ever_incorrect"]
    }
    for access in store.list("answer_access", user_id=user["id"]):
        rows.setdefault(
            access["problem_id"],
            {"problem_id": access["problem_id"], "updated_at": access["created_at"]},
        )
    return list(rows.values())


@app.get("/api/v1/me")
def me(request: Request):
    user = current_user(request, False)
    if not user:
        return {"user": None}
    states = store.list("user_problem_progress", user_id=user["id"])
    days = store.list("daily_assignments", user_id=user["id"])
    return {
        "user": public_user(user),
        "stats": {
            "practiced": len(states),
            "correct": sum(p["ever_correct"] for p in states),
            "mistakes": len(mistake_rows(user, states)),
            "checkins": sum(bool(d["completed_at"]) for d in days),
        },
        "daily": next((d for d in days if d["local_date"] == today()), None),
    }


@app.patch("/api/v1/me/profile")
def edit_profile(body: dict, request: Request):
    user = current_user(request)
    nickname = str(body.get("nickname", "")).strip()
    if not nickname or len(nickname) > 30:
        raise HTTPException(400, "昵称需要 1 至 30 个字符。")
    user["nickname"] = nickname
    store.put("profiles", user)
    return public_user(user)


class AIKeyInput(BaseModel):
    api_key: SecretStr
    provider: Literal["openai", "deepseek"] | None = None
    model: str = Field(default="", max_length=120)
    vision_model: str = Field(default="", max_length=120)


def ai_key_status(user):
    data = user_ai.status(user["id"])
    data["available"] = ai.enabled()
    data["reason"] = data["reason"] or ai.reason()
    data["mode"] = "personal" if data["configured"] else "public"
    data["public_available"] = bool(config.AI_ALLOW_SERVER_KEY and config.AI_ENABLED)
    data["public_model"] = config.AI_MODEL
    return data


def ai_key_table_missing(exc):
    return exc.response.status_code in (400, 404)


@app.get("/api/v1/me/ai-key")
def read_ai_key(request: Request):
    user = current_user(request)
    try:
        return ai_key_status(user)
    except httpx.HTTPStatusError as exc:
        if ai_key_table_missing(exc):
            raise HTTPException(
                503, "AI 密钥功能待管理员完成数据库更新。"
            ) from exc
        raise


@app.put("/api/v1/me/ai-key")
def save_ai_key(body: AIKeyInput, request: Request):
    user = current_user(request)
    from .rate_limit import allow

    if not allow("ai-key:" + user["id"], 5, 60):
        raise HTTPException(429, "保存密钥过于频繁，请稍后再试。")
    try:
        value = user_ai.normalize(body.api_key.get_secret_value())
        settings = (
            user_ai.normalize_settings(body.provider, body.model, body.vision_model)
            if body.provider else None
        )
        user_ai.ensure_ready()  # 先确认服务端能加密，避免白跑一次校验请求
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except user_ai.KeyUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    try:
        user_ai.verify(value, settings) if settings else user_ai.verify(value)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except user_ai.KeyUnavailable as exc:
        raise HTTPException(502, str(exc)) from exc
    try:
        user_ai.save(user["id"], value, settings)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except user_ai.KeyUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except httpx.HTTPStatusError as exc:
        if ai_key_table_missing(exc):
            raise HTTPException(
                503, "AI 密钥功能待管理员完成数据库更新。"
            ) from exc
        raise
    ai.clear_user()
    ai.bind_user(user["id"])
    return ai_key_status(user)


@app.delete("/api/v1/me/ai-key")
def delete_ai_key(request: Request):
    user = current_user(request)
    from .rate_limit import allow

    if not allow("ai-key:" + user["id"], 5, 60):
        raise HTTPException(429, "操作过于频繁，请稍后再试。")
    try:
        user_ai.remove(user["id"])
    except httpx.HTTPStatusError as exc:
        if ai_key_table_missing(exc):
            raise HTTPException(
                503, "AI 密钥功能待管理员完成数据库更新。"
            ) from exc
        raise
    ai.clear_user()
    ai.bind_user(user["id"])
    return ai_key_status(user)


@app.get("/api/v1/problems")
def problems(
    request: Request,
    page: int = 1,
    page_size: int | None = None,
    page_size_alias: int | None = Query(None, alias="pageSize"),
):
    if page_size is None:
        page_size = 12 if page_size_alias is None else page_size_alias
    elif page_size_alias is not None and page_size_alias != page_size:
        raise HTTPException(400, "page_size 和 pageSize 必须一致。")
    if page < 1 or not 1 <= page_size <= 100:
        raise HTTPException(400, "分页参数无效。")
    user = current_user(request, False)
    with read_store(store) as reader:
        if hasattr(store, "problem_page"):
            result = store.problem_page(filters_for(request), page, page_size)
            total, rows = result["total"], result["rows"]
        else:
            all_rows = filtered(filters_for(request), reader)
            total = len(all_rows)
            rows = all_rows[(page - 1) * page_size : page * page_size]
        if hasattr(reader, "prepare_problems"):
            reader.prepare_problems(rows, user)
        return {
            "total": total,
            "items": [public_problem(p, user, reader) for p in rows],
        }


@app.get("/api/v1/problems/{pid}")
def get_problem(pid: str, request: Request):
    p, user = problem_or_404(pid), current_user(request, False)
    with read_store(store) as reader:
        if hasattr(reader, "prepare_problems"):
            reader.prepare_problems([p], user)
        return public_problem(p, user, reader)


def can_read_answer(user, pid):
    return bool(
        user
        and (
            progress(user, pid)
            or store.get("answer_access", user_id=user["id"], problem_id=pid)
        )
    )


@app.get("/api/v1/problems/{pid}/answer")
def answer(pid: str, request: Request):
    problem_or_404(pid)
    user = current_user(request)
    if not can_read_answer(user, pid):
        raise HTTPException(403, "请先提交作答或点击“不会”，再查看参考答案。")
    a = store.get("problem_answers", problem_id=pid)
    if not a:
        raise HTTPException(404, "参考答案尚未整理。")
    with read_store(store) as reader:
        if hasattr(reader, "prime"):
            reader.prime("media_assets", a["images"])
        return {
            **a,
            "text": a.get("text", ""),
            "images": images_info(a["images"], reader, strict=False),
        }


class GiveUpInput(BaseModel):
    problem_version: int = Field(ge=1)


@app.post("/api/v1/me/problems/{pid}/give-up")
def give_up(pid: str, body: GiveUpInput, request: Request):
    user = current_user(request)
    p = problem_or_404(pid)
    if body.problem_version != p["version"]:
        raise HTTPException(409, "题目已修改，请刷新后重试。")
    # Answer access is separate from a submission, grading and daily check-in.
    store.put(
        "answer_access",
        {
            "id": user["id"] + ":" + pid,
            "user_id": user["id"],
            "problem_id": pid,
            "created_at": now(),
        },
    )
    return public_problem(p, user)


@app.get("/api/v1/practice/random")
def random_problem(
    request: Request, exclude: str | None = None, resume: str | None = None
):
    p, user = (
        choose(filters_for(request), exclude, resume),
        current_user(request, False),
    )
    with read_store(store) as reader:
        if hasattr(reader, "prepare_problems"):
            reader.prepare_problems([p], user)
        return public_problem(p, user, reader)


@app.get("/api/v1/practice/daily")
def daily_status(request: Request):
    user = current_user(request)
    return {
        "assignment": store.get(
            "daily_assignments", user_id=user["id"], local_date=today()
        ),
    }


class DailyFilters(BaseModel):
    year: str | StrictInt | list[str | StrictInt] | None = None
    type: str | list[str] | None = None
    tag: str | None = None
    knowledge: str | None = None
    q: str | None = None

    @field_validator("year")
    @classmethod
    def normalize_year(cls, value):
        return str(value) if isinstance(value, int) else value


@app.post("/api/v1/practice/daily")
def daily(request: Request, body: DailyFilters):
    user = current_user(request)
    assignment = assign_daily(user, body.model_dump(exclude_none=True))
    p = problem_or_404(assignment["problem_id"])
    with read_store(store) as reader:
        if hasattr(reader, "prepare_problems"):
            reader.prepare_problems([p], user)
        return {"assignment": assignment, "problem": public_problem(p, user, reader)}


@app.put("/api/v1/me/problems/{pid}/submission")
def submit(pid: str, body: Submission, request: Request):
    user = current_user(request)
    p = problem_or_404(pid)
    if body.problem_version != p["version"]:
        raise HTTPException(409, "题目已修改，请刷新后再提交。")
    validate_images(body.image_ids, user, "submission")
    if p["grading_mode"] == "choice":
        options = set(body.options)
        if (
            not options
            or not options <= set(p["choice_options"])
            or (not p["multiple"] and len(options) != 1)
        ):
            raise HTTPException(400, "请选择有效选项。")
        a = store.get("problem_answers", problem_id=pid)
        result = "correct" if options == set(a["correct_options"]) else "incorrect"
        text = ", ".join(sorted(options))
    else:
        text = body.text.strip()
        if not text and not body.image_ids:
            raise HTTPException(400, "请填写作答或上传作答图片。")
        result = "pending"
    apply_progress(user, p, text, body.image_ids, result)
    return public_problem(p, user)


@app.patch("/api/v1/me/problems/{pid}/self-assessment")
def assess(pid: str, body: Assessment, request: Request):
    user = current_user(request)
    p = problem_or_404(pid)
    if p["grading_mode"] != "self_assessment":
        raise HTTPException(400, "选择题不接受自评。")
    apply_progress(user, p, "", [], body.result, body.revision)
    return public_problem(p, user)


@app.post("/api/v1/me/problems/{pid}/grade")
def grade(pid: str, body: GradingInput, request: Request):
    user = current_user(request)
    p = problem_or_404(pid)
    if body.problem_version != p["version"]:
        raise HTTPException(409, "题目已修改，请刷新后重试。")
    if p["grading_mode"] == "choice":
        raise HTTPException(400, "选择题已自动判分。")
    from .rate_limit import allow

    if not allow("grade:" + user["id"], 20, 60):
        raise HTTPException(429, "判分请求过于频繁，请稍后再试。")
    state = progress(user, pid)
    if not state:
        raise HTTPException(403, "请先提交作答。")
    if state["result"] != "pending":
        raise HTTPException(409, "本次作答已判分或已自检，请刷新后重试。")
    if state["revision"] != body.revision:
        raise HTTPException(409, "作答已更新，请刷新后重新核对。")
    a = store.get("problem_answers", problem_id=pid)
    if not a or not (a.get("text") or "").strip():
        return grading_fallback(p, user, "题目缺少文字详解，请自检")
    submitted = (state.get("text") or "").strip()
    transcript = ""
    if not submitted and state.get("image_ids"):
        # 纯图片作答：先用视觉模型转写为文字，再走既有判分引擎。
        try:
            transcribed = vision.transcribe(user, p, state, store)
        except vision.VisionUnavailable as exc:
            logging.getLogger("mathonline").warning(
                "Image transcription unavailable: %s", type(exc).__name__
            )
            return grading_fallback(p, user, str(exc) or "图片作答转写暂不可用，请自检")
        submitted = transcribed["text"]
        transcript = transcribed["text"]
    if not submitted:
        return grading_fallback(p, user, "没有可判分的作答文字，请自检")
    try:
        graded = grading.judge(p, a, submitted)
    except ValueError as exc:
        raise HTTPException(400, "该题不支持 AI 判分。") from exc
    if graded is None:
        return grading_fallback(
            p, user, grading.failure_reason() or ai.reason() or "AI 判分暂不可用，请自检"
        )
    try:
        apply_progress(
            user, p, "", [], graded["result"], body.revision, result_source="ai",
            grading_snapshot={**graded, "transcript": transcript},
        )
    except HTTPException:
        raise
    except Exception as exc:
        logging.getLogger("mathonline").error(
            "AI grading snapshot failed: %s", type(exc).__name__
        )
        raise HTTPException(
            503, "AI 判分未保存，请确认数据库已更新后重试或自检。"
        ) from exc
    return {"available": True, "reason": "", "problem": public_problem(p, user)}


@app.get("/api/v1/me/history")
def history(request: Request, scope: str = "all", page: int = 1):
    user = current_user(request)
    if scope == "mistakes":
        states = mistake_rows(user)
        states.sort(key=lambda p: p["updated_at"], reverse=True)
    else:
        states = store.list("user_problem_progress", user_id=user["id"])
        if scope == "recent_mistakes":
            states = [p for p in states if p["result"] == "incorrect"]
        states.sort(key=lambda p: p["last_at"], reverse=True)
    rows = [store.get("problems", id=p["problem_id"]) for p in states]
    rows = [p for p in rows if p and visible(p)]
    return {
        "total": len(rows),
        "items": [
            public_problem(p, user) for p in rows[max(0, page - 1) * 12 : page * 12]
        ],
    }


@app.delete("/api/v1/me/mistakes/{pid}")
def master_mistake(pid: str, request: Request):
    user = current_user(request)
    # Update only membership; do not manufacture a correct submission or remove history.
    try:
        existing = store.get("user_mistakes", user_id=user["id"], problem_id=pid)
    except httpx.HTTPStatusError as exc:
        if missing_mistake_table(exc):
            raise HTTPException(
                503, "错题移出功能待管理员完成数据库更新，请稍后重试。"
            ) from exc
        raise
    if existing:
        store.put(
            "user_mistakes",
            {
                "id": user["id"] + ":" + pid,
                "user_id": user["id"],
                "problem_id": pid,
                "active": False,
                "updated_at": now(),
            },
        )
    return {"ok": True}


def analysis_stats(user):
    states = store.list("user_problem_progress", user_id=user["id"])
    mistakes = mistake_rows(user, states)
    try:
        papers = store.list("mock_papers", user_id=user["id"])
    except httpx.HTTPStatusError as exc:
        if not missing_mistake_table(exc):
            raise
        papers = []
    try:
        variant_rows = store.list("practice_variants", user_id=user["id"])
    except httpx.HTTPStatusError as exc:
        if not missing_mistake_table(exc):
            raise
        variant_rows = []
    return analysis.build(
        user,
        store,
        [row["problem_id"] for row in mistakes],
        states=states,
        mock_papers=papers,
        variants=variant_rows,
    )


def analysis_cache(user):
    try:
        return store.get("learning_analyses", id=user["id"])
    except httpx.HTTPStatusError as exc:
        if missing_mistake_table(exc):
            return None
        raise


def cached_report(row, stats):
    if not row or row.get("fingerprint") != stats["fingerprint"]:
        return None
    if row.get("model") != ai.model_name():
        return None
    report = row.get("report")
    if not isinstance(report, dict) or not report:
        return None
    return {
        **report,
        "model": row.get("model") or "",
        "created_at": row.get("created_at") or "",
    }


@app.get("/api/v1/me/analysis")
def my_analysis(request: Request):
    user = current_user(request)
    stats = analysis_stats(user)
    report = cached_report(analysis_cache(user), stats)
    return {
        "stats": stats,
        "report": report,
        "available": ai.enabled(),
        "reason": ai.reason(),
    }


@app.post("/api/v1/me/analysis")
def generate_my_analysis(request: Request, refresh: bool = False):
    user = current_user(request)
    stats = analysis_stats(user)
    cached = cached_report(analysis_cache(user), stats)
    if cached and not refresh:
        return {"stats": stats, "report": cached, "available": True, "reason": ""}
    if not ai.enabled():
        raise HTTPException(503, ai.reason() or "AI 学情分析未配置，请联系管理员。")
    from .rate_limit import allow

    if not allow("analysis:" + user["id"], 6, 60):
        raise HTTPException(429, "分析请求过于频繁，请稍后再试。")
    try:
        report = analysis.generate_report(stats)
    except ai.AIUnavailable as exc:
        logging.getLogger("mathonline").warning(
            "AI analysis unavailable: %s", type(exc).__name__
        )
        raise HTTPException(
            503, ai.reason() or str(exc) or "AI 分析暂不可用，请稍后再试。"
        ) from exc
    created = now()
    store.put(
        "learning_analyses",
        {
            "id": user["id"],
            "fingerprint": stats["fingerprint"],
            "stats": stats,
            "report": report,
            "model": ai.model_name(),
            "created_at": created,
        },
    )
    return {
        "stats": stats,
        "report": {**report, "model": ai.model_name(), "created_at": created},
        "available": True,
        "reason": "",
    }


class MockPaperInput(BaseModel):
    subject: Literal["微积分上", "微积分下", "线性代数", "概率论"]
    difficulty: Literal["standard", "easier", "harder"] = "standard"


class MockAnswer(BaseModel):
    item_id: str = Field(min_length=1, max_length=80)
    text: str = Field(default="", max_length=8000)
    options: list[str] = Field(default_factory=list, max_length=8)
    image_ids: list[str] = Field(default_factory=list, max_length=vision.MAX_IMAGES)


class MockSubmission(BaseModel):
    answers: list[MockAnswer] = Field(default_factory=list, max_length=40)


class MockItemReview(BaseModel):
    result: Literal["correct", "incorrect"]


def mock_table_error(exc):
    return missing_mistake_table(exc)


def mock_paper_or_404(pid, user):
    try:
        paper = store.get("mock_papers", id=pid)
    except httpx.HTTPStatusError as exc:
        if mock_table_error(exc):
            raise HTTPException(
                503, "模拟卷功能待管理员完成数据库更新，请稍后重试。"
            ) from exc
        raise
    if not paper or paper["user_id"] != user["id"]:
        raise HTTPException(404, "模拟卷不存在。")
    return paper


def mock_summary(paper):
    return {
        "id": paper["id"],
        "subject": paper["subject"],
        "title": paper["title"],
        "status": paper["status"],
        "score": paper.get("score", 0),
        "max_score": paper.get("max_score", 0),
        "duration_minutes": paper.get("duration_minutes"),
        "ai_items": sum(1 for item in paper["items"] if item.get("origin") == "ai"),
        "created_at": paper.get("created_at"),
        "submitted_at": paper.get("submitted_at"),
    }


def mock_payload(paper):
    payload = mockexam.paper_payload(paper)
    if paper["status"] == "submitted":
        for item in payload["items"]:
            item["my_images"] = images_info(item.pop("my_image_ids"), strict=False)
    return payload


@app.get("/api/v1/mock/subjects")
def mock_subjects(request: Request):
    user = current_user(request, False)
    return {
        "subjects": mockexam.subjects_overview(store.list("problems")),
        "ai": ai.model_ready(),
        "ai_key": bool(user and ai.enabled()),
    }


@app.get("/api/v1/mock/papers")
def my_mock_papers(request: Request):
    user = current_user(request)
    try:
        rows = store.list("mock_papers", user_id=user["id"])
    except httpx.HTTPStatusError as exc:
        if mock_table_error(exc):
            raise HTTPException(
                503, "模拟卷功能待管理员完成数据库更新，请稍后重试。"
            ) from exc
        raise
    rows.sort(key=lambda paper: paper.get("created_at") or "", reverse=True)
    return {"total": len(rows), "items": [mock_summary(paper) for paper in rows]}


@app.post("/api/v1/mock/papers")
def create_mock_paper(body: MockPaperInput, request: Request):
    user = current_user(request)
    from .rate_limit import allow

    if not allow("mock:" + user["id"], 3, 120):
        raise HTTPException(429, "组卷请求过于频繁，请稍后再试。")
    problems = store.list("problems")
    answers = {a["problem_id"]: a for a in store.list("problem_answers")}
    seen = {
        row["problem_id"]
        for row in store.list("user_problem_progress", user_id=user["id"])
    }
    try:
        paper = mockexam.create_paper(
            user, body.subject, body.difficulty, problems, answers, seen, store
        )
    except mockexam.MockUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    store.put("mock_papers", paper)
    return mockexam.paper_payload(paper)


@app.get("/api/v1/mock/papers/{pid}")
def get_mock_paper(pid: str, request: Request):
    user = current_user(request)
    return mock_payload(mock_paper_or_404(pid, user))


@app.put("/api/v1/mock/papers/{pid}/submission")
def submit_mock_paper(pid: str, body: MockSubmission, request: Request):
    user = current_user(request)
    paper = mock_paper_or_404(pid, user)
    if paper["status"] != "ready":
        raise HTTPException(409, "该模拟卷已交卷，不能重复提交。")
    from .rate_limit import allow

    if not allow("mock-submit:" + user["id"], 6, 60):
        raise HTTPException(429, "交卷过于频繁，请稍后再试。")
    items = {item["id"]: item for item in paper["items"]}
    submitted = {answer.item_id: answer for answer in body.answers}
    if len(submitted) != len(body.answers):
        raise HTTPException(400, "同一道题只能提交一份作答。")
    answers = {}
    for item_id, answer in submitted.items():
        item = items.get(item_id)
        if item is None:
            raise HTTPException(400, "作答题目不属于本模拟卷。")
        kind = item["type"]
        if answer.image_ids:
            if kind != "solution":
                raise HTTPException(400, "只有解答题可以上传作答图片。")
            validate_images(answer.image_ids, user, "submission")
        if kind == "choice":
            options = set(answer.options)
            if not options:
                continue
            if not options.issubset(item["choice_options"]) or (
                not item.get("multiple") and len(options) != 1
            ):
                raise HTTPException(400, "请选择有效选项。")
        elif not (answer.text.strip() or answer.image_ids):
            continue
        answers[item_id] = answer.model_dump(exclude={"item_id"})
    if not answers:
        raise HTTPException(400, "请至少作答一题后再交卷。")
    mockexam.grade_answers(paper, answers, user, store)
    store.put("mock_papers", paper)
    return mock_payload(paper)


@app.patch("/api/v1/mock/papers/{pid}/items/{item_id}")
def review_mock_item(pid: str, item_id: str, body: MockItemReview, request: Request):
    user = current_user(request)
    paper = mock_paper_or_404(pid, user)
    if paper["status"] != "submitted":
        raise HTTPException(409, "请先交卷，再自评。")
    item = next((row for row in paper["items"] if row["id"] == item_id), None)
    if not item:
        raise HTTPException(404, "题目不存在。")
    if item.get("result") != "pending":
        raise HTTPException(409, "该题已有结论。")
    item["result"] = body.result
    item["score"] = item["points"] if body.result == "correct" else 0
    item["feedback"] = "已自评"
    paper["score"] = sum(row["score"] for row in paper["items"])
    paper["knowledge_summary"] = mockexam.knowledge_summary(paper)
    paper["updated_at"] = now()
    store.put("mock_papers", paper)
    return mock_payload(paper)


@app.delete("/api/v1/mock/papers/{pid}")
def delete_mock_paper(pid: str, request: Request):
    user = current_user(request)
    mock_paper_or_404(pid, user)
    store.delete("mock_papers", id=pid)
    return {"ok": True}


class VariantReview(BaseModel):
    result: Literal["correct", "incorrect"]


def variant_or_404(vid, user):
    try:
        row = store.get("practice_variants", id=vid)
    except httpx.HTTPStatusError as exc:
        if mock_table_error(exc):
            raise HTTPException(
                503, "变式练习功能待管理员完成数据库更新，请稍后重试。"
            ) from exc
        raise
    if not row or row["user_id"] != user["id"]:
        raise HTTPException(404, "变式题不存在。")
    return row


@app.post("/api/v1/me/problems/{pid}/variants")
def create_practice_variant(pid: str, request: Request):
    user = current_user(request)
    problem = problem_or_404(pid)
    answer = store.get("problem_answers", problem_id=pid)
    if not answer or not (answer.get("text") or "").strip():
        raise HTTPException(400, "该题缺少文字答案，暂不能生成变式题。")
    from .rate_limit import allow

    if not allow("variant:" + user["id"], 6, 60):
        raise HTTPException(429, "变式题生成过于频繁，请稍后再试。")
    try:
        row = variants.create_variant(user, problem, answer, store)
    except ai.AIUnavailable as exc:
        raise HTTPException(
            503, ai.reason() or str(exc) or "AI 变式练习未配置，请联系管理员。"
        ) from exc
    except question_gen.GenerationError as exc:
        raise HTTPException(
            503,
            "这道题暂时无法生成可靠的变式，请换一道题或稍后再试。",
        ) from exc
    return variants.variant_payload(row)


@app.get("/api/v1/me/variants")
def my_variants(
    request: Request,
    problem_id: str = "",
    limit: int = Query(default=20, ge=1, le=50),
):
    user = current_user(request)
    where = {"user_id": user["id"]}
    if problem_id:
        where["problem_id"] = problem_id
    try:
        rows = store.list("practice_variants", **where)
    except httpx.HTTPStatusError as exc:
        if mock_table_error(exc):
            raise HTTPException(
                503, "变式练习功能待管理员完成数据库更新，请稍后重试。"
            ) from exc
        raise
    rows.sort(key=lambda row: row.get("created_at") or "", reverse=True)
    return {"items": [variants.variant_payload(row) for row in rows[:limit]]}


@app.get("/api/v1/me/variants/{vid}/answer")
def variant_answer(vid: str, request: Request):
    user = current_user(request)
    return variants.variant_payload(variant_or_404(vid, user), include_answer=True)


@app.patch("/api/v1/me/variants/{vid}")
def review_variant(vid: str, body: VariantReview, request: Request):
    user = current_user(request)
    row = variant_or_404(vid, user)
    if row.get("result"):
        raise HTTPException(409, "这道变式题已自评。")
    variants.mark_result(row, body.result)
    store.put("practice_variants", row)
    return variants.variant_payload(row, include_answer=True)


@app.get("/api/v1/me/likes")
def my_likes(request: Request):
    user = current_user(request)
    likes = store.list("likes", user_id=user["id"])
    ps = []
    ss = []
    for like in likes:
        if like["kind"] == "problem":
            p = store.get("problems", id=like["target_id"])
            if p and visible(p):
                ps.append(public_problem(p, user))
        else:
            s = store.get("solutions", id=like["target_id"])
            if s and s["status"] == "approved":
                ss.append(decorate_content(s, user))
    return {"problems": ps, "solutions": ss}


@app.get("/api/v1/me/solutions")
def my_solutions(request: Request):
    user = current_user(request)
    return [
        decorate_content(s, user) for s in store.list("solutions", user_id=user["id"])
    ]


def decorate_content(s, user=None):
    author = store.get("profiles", id=s["user_id"])
    r = {
        **s,
        "author": author["nickname"] if author else "同学",
        "author_avatar_url": avatar_url(author),
    }
    if "image_ids" in s:
        r["images"] = images_info(s["image_ids"])
    r["likes"] = len(store.list("likes", kind="solution", target_id=s["id"]))
    r["liked"] = bool(
        user and store.get("likes", id=user["id"] + ":solution:" + s["id"])
    )
    return r


@app.get("/api/v1/forum")
def forum(page: int = Query(1, ge=1), page_size: int = Query(12, ge=1, le=50)):
    result = store.forum_page(page, page_size)
    with read_store(store) as reader:
        if hasattr(reader, "prime"):
            reader.prime(
                "media_assets",
                [aid for row in result["rows"] for aid in row["image_ids"]],
            )
        items = [
            {
                "id": row["id"],
                "author": (row["author"] or {}).get("nickname", "同学"),
                "author_avatar_url": avatar_url(row["author"]),
                "body": row["body"],
                "images": images_info(row["image_ids"], reader),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "problem": {
                    key: row["problem"][key]
                    for key in ("id", "title", "type", "year", "tags")
                },
            }
            for row in result["rows"]
        ]
    return {
        "items": items,
        "total": result["total"],
        "page": page,
        "page_size": page_size,
    }


@app.get("/api/v1/problems/{pid}/solutions")
def solutions(pid: str, request: Request):
    problem_or_404(pid)
    user = current_user(request, False)
    rows = store.list("solutions", problem_id=pid)
    return [
        decorate_content(s, user)
        for s in rows
        if s["status"] == "approved" or (user and s["user_id"] == user["id"])
    ]


@app.post("/api/v1/problems/{pid}/solutions")
def publish_solution(pid: str, body: Content, request: Request):
    user = current_user(request)
    p = problem_or_404(pid)
    state = progress(user, pid)
    if not state or state["correct_version"] != p["version"]:
        raise HTTPException(403, "先完成本版本的题目并标记正确，再分享题解。")
    validate_images(body.image_ids, user, "solution")
    if not body.body.strip() and not body.image_ids:
        raise HTTPException(400, "请填写题解或上传图片。")
    sid = user["id"] + ":" + pid
    with atomic_store(store) as tx:
        latest = tx.get("problems", id=pid)
        state = tx.get("user_problem_progress", user_id=user["id"], problem_id=pid)
        if not state or state["correct_version"] != latest["version"]:
            raise HTTPException(409, "题目已修改，请重新核对后发布。")
        old = tx.get("solutions", id=sid)
        if old and body.version != old["version"]:
            raise HTTPException(409, "题解已修改，请刷新后编辑。")
        row = {
            "id": sid,
            "user_id": user["id"],
            "problem_id": pid,
            "body": body.body.strip(),
            "image_ids": body.image_ids,
            "status": "pending",
            "version": old["version"] + 1 if old else 1,
            "created_at": old["created_at"] if old else now(),
            "updated_at": now(),
        }
        tx.put("solutions", row)
    return decorate_content(row, user)


@app.delete("/api/v1/solutions/{sid}")
def remove_solution(sid: str, request: Request):
    user = current_user(request)
    s = store.get("solutions", id=sid)
    if not s or s["user_id"] != user["id"]:
        raise HTTPException(403, "仅作者可以隐藏题解。")
    with atomic_store(store) as tx:
        s = tx.get("solutions", id=sid)
        s["status"] = "hidden"
        s["version"] += 1
        s["updated_at"] = now()
        tx.put("solutions", s)
    return {"ok": True}


@app.get("/api/v1/solutions/{sid}/comments")
def comments(sid: str, request: Request):
    s = store.get("solutions", id=sid)
    user = current_user(request, False)
    if not s or s["status"] != "approved":
        raise HTTPException(404, "题解不可见。")
    problem_or_404(s["problem_id"])
    return [
        decorate_content(c, user)
        for c in store.list("comments", solution_id=sid)
        if c["status"] == "approved" or (user and c["user_id"] == user["id"])
    ]


@app.post("/api/v1/solutions/{sid}/comments")
def add_comment(sid: str, body: Content, request: Request):
    user = current_user(request)
    s = store.get("solutions", id=sid)
    if not s or s["status"] != "approved":
        raise HTTPException(404, "题解不可见。")
    problem_or_404(s["problem_id"])
    if not body.body.strip() or len(body.body) > 2000:
        raise HTTPException(400, "评论需要 1 至 2000 个字符。")
    c = {
        "id": str(uuid4()),
        "solution_id": sid,
        "user_id": user["id"],
        "body": body.body.strip(),
        "status": "pending",
        "created_at": now(),
    }
    store.put("comments", c)
    return decorate_content(c, user)


@app.api_route("/api/v1/{kind}/{target}/like", methods=["PUT", "DELETE"])
def like(kind: str, target: str, request: Request):
    user = current_user(request)
    if kind == "problems":
        problem_or_404(target)
        category = "problem"
        owner = None
    elif kind == "solutions":
        s = store.get("solutions", id=target)
        if not s or s["status"] != "approved":
            raise HTTPException(404, "题解不可见。")
        problem_or_404(s["problem_id"])
        category = "solution"
        owner = s["user_id"]
    else:
        raise HTTPException(404, "目标不存在。")
    lid = user["id"] + ":" + category + ":" + target
    with atomic_store(store) as tx:
        if request.method == "DELETE":
            tx.delete("likes", id=lid)
        else:
            old = tx.get("likes", id=lid)
            tx.put(
                "likes",
                {
                    "id": lid,
                    "user_id": user["id"],
                    "target_id": target,
                    "kind": category,
                    "created_at": old["created_at"] if old else now(),
                },
            )
            if owner:
                notify(owner, user["id"], target, "like", "like:" + lid, tx)
    return {"liked": request.method == "PUT"}


@app.get("/api/v1/me/notifications")
def notifications(request: Request):
    user = current_user(request)
    rows = store.list("notifications", user_id=user["id"])
    return sorted(rows, key=lambda n: n["created_at"], reverse=True)[:100]


@app.patch("/api/v1/me/notifications/{nid}")
def read_notification(nid: str, request: Request):
    user = current_user(request)
    n = store.get("notifications", id=nid, user_id=user["id"])
    if not n:
        raise HTTPException(404, "通知不存在。")
    n["is_read"] = True
    store.put("notifications", n)
    return n


def save_storage_object(path: str, raw: bytes):
    if config.MODE == "local":
        destination = config.ROOT / "data" / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
    else:
        store.request(
            "POST",
            f"/storage/v1/object/{config.BUCKET}/{path}",
            headers={"Content-Type": "image/webp"},
            content=raw,
        )


def remove_storage_object(path: str):
    if config.MODE == "local":
        (config.ROOT / "data" / path).unlink(missing_ok=True)
    else:
        store.request(
            "DELETE",
            f"/storage/v1/object/{config.BUCKET}",
            json={"prefixes": [path]},
        )


@app.post("/api/v1/uploads")
async def upload(
    request: Request, file: UploadFile = File(...), purpose: str = Form("submission")
):
    user = current_user(request)
    if purpose not in ("submission", "solution", "question", "answer"):
        raise HTTPException(400, "图片用途无效。")
    if purpose in ("question", "answer"):
        require_admin(request)
    if (
        sum(
            asset["purpose"] != "avatar"
            for asset in store.list("media_assets", owner_id=user["id"])
        )
        >= 200
    ):
        raise HTTPException(400, "已达到试用上传配额，请联系管理员清理未使用图片。")
    raw = await file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(400, "单张图片不得超过 5 MB。")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if (
                im.format not in ("JPEG", "PNG", "WEBP")
                or im.width * im.height > 25_000_000
            ):
                raise ValueError()
            im.load()
            width, height = im.size
            out = io.BytesIO()
            im.convert("RGB").save(out, format="WEBP", quality=92)
            raw = out.getvalue()
    except (UnidentifiedImageError, ValueError, OSError, Image.DecompressionBombError):
        raise HTTPException(
            400, "请选择有效的 JPEG、PNG 或 WebP 图片（最多 2500 万像素）。"
        )
    aid = str(uuid4())
    path = "uploads/" + user["id"] + "/" + aid + ".webp"
    save_storage_object(path, raw)
    store.put(
        "media_assets",
        {
            "id": aid,
            "owner_id": user["id"],
            "purpose": purpose,
            "path": path,
            "content_type": "image/webp",
            "width": width,
            "height": height,
            "problem_id": None,
            "source_path": "",
            "created_at": now(),
        },
    )
    return asset_info(aid)


AVATAR_MAX_BYTES = 2 * 1024 * 1024
AVATAR_SIZE = 256


def avatar_bytes(raw: bytes) -> bytes:
    with Image.open(io.BytesIO(raw)) as image:
        if image.format not in ("JPEG", "PNG", "WEBP"):
            raise ValueError()
        image = ImageOps.exif_transpose(image)
        image.load()
        if image.width * image.height > 25_000_000:
            raise ValueError()
        side = min(image.size)
        left = (image.width - side) // 2
        top = (image.height - side) // 2
        image = image.crop((left, top, left + side, top + side)).convert("RGB")
        image = image.resize((AVATAR_SIZE, AVATAR_SIZE), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        image.save(out, format="WEBP", quality=88)
        return out.getvalue()


@app.post("/api/v1/me/avatar")
async def upload_avatar(request: Request, file: UploadFile = File(...)):
    user = current_user(request)
    raw = await file.read(AVATAR_MAX_BYTES + 1)
    if len(raw) > AVATAR_MAX_BYTES:
        raise HTTPException(400, "头像图片不得超过 2 MB。")
    try:
        raw = avatar_bytes(raw)
    except (UnidentifiedImageError, ValueError, OSError, Image.DecompressionBombError):
        raise HTTPException(400, "请选择有效的 JPEG、PNG 或 WebP 头像图片。")
    aid = str(uuid4())
    path = f"uploads/{user['id']}/avatar-{aid}.webp"
    save_storage_object(path, raw)
    old = user.get("avatar_asset_id")
    store.put(
        "media_assets",
        {
            "id": aid,
            "owner_id": user["id"],
            "purpose": "avatar",
            "path": path,
            "content_type": "image/webp",
            "width": AVATAR_SIZE,
            "height": AVATAR_SIZE,
            "problem_id": None,
            "source_path": "",
            "created_at": now(),
        },
    )
    user["avatar_asset_id"] = aid
    store.put("profiles", user)
    if old and old != aid:
        try:
            old_asset = store.get("media_assets", id=old)
            if old_asset and old_asset["purpose"] == "avatar":
                remove_storage_object(old_asset["path"])
                store.delete("media_assets", id=old)
        except Exception:
            logging.getLogger("mathonline").warning(
                "旧头像清理失败：%s", old, exc_info=True
            )
    return {"user": public_user(user)}


@app.get("/api/v1/media/{aid}")
def media(aid: str, request: Request):
    a = store.get("media_assets", id=aid)
    user = current_user(request, False)
    if not a:
        raise HTTPException(404, "图片不存在。")
    allowed = bool(
        user
        and a["owner_id"] == user["id"]
        and a["purpose"] not in ("question", "answer")
    )
    if a["purpose"] in ("question", "answer"):
        # Original screenshots stay in the database/storage for maintenance,
        # but are not public web content. Only administrators may open them.
        # Figures embedded in the text version are still part of the text and
        # follow the normal problem visibility / answer-unlock rules.
        if user and user["role"] == "admin":
            allowed = True
        elif str(a.get("source_path") or "").startswith(
            "devided-math-text/"
        ) and a.get("problem_id"):
            inline_problem = store.get("problems", id=a["problem_id"])
            if inline_problem and visible(inline_problem) and (
                a["purpose"] == "question"
                or can_read_answer(user, inline_problem["id"])
            ):
                allowed = True
    elif a["purpose"] == "solution":
        allowed = allowed or bool(user and user["role"] in ("admin", "moderator"))
        for s in store.list("solutions", status="approved"):
            if aid in s["image_ids"] and visible(
                store.get("problems", id=s["problem_id"])
            ):
                allowed = True
                break
    elif a["purpose"] == "avatar":
        allowed = True
    if not allowed:
        raise HTTPException(403, "图片仅对本人或符合可见性规则的内容开放。")
    if config.MODE == "supabase":
        data = store.request(
            "POST",
            f"/storage/v1/object/sign/{config.BUCKET}/{a['path']}",
            json={"expiresIn": 300},
        )
        return RedirectResponse(config.SB_URL + "/storage/v1" + data["signedURL"])
    path = (
        config.ROOT
        / "data"
        / (a["path"] if a["path"].startswith("uploads/") else "assets/" + a["path"])
    )
    if not path.is_file():
        raise HTTPException(404, "图片文件缺失，请联系管理员。")
    return FileResponse(
        path,
        media_type=a["content_type"],
        headers={
            "Cache-Control": "public, max-age=3600"
            if a["purpose"] == "avatar"
            else "private, no-store"
        },
    )


@app.get("/api/v1/admin/problems")
def admin_problems(
    request: Request,
    page: int | None = Query(default=None, ge=1),
    page_size: int = Query(default=30, ge=1, le=60),
    q: str = "",
    pid: str = "",
    status: Literal["", "draft", "published", "archived"] = "",
):
    require_admin(request)
    with read_store(store) as reader:
        result = []
        rows = reader.list("problems")
        if pid:
            rows = [p for p in rows if p["id"] == pid]
        if status:
            rows = [p for p in rows if p["status"] == status]
        if q:
            rows = [p for p in rows if q.lower() in (p["title"] + p["id"]).lower()]
        rows = sorted(rows, key=lambda p: (-p["year"], p["id"]))
        total = len(rows)
        if page is not None:
            rows = rows[(page - 1) * page_size : page * page_size]
        if hasattr(reader, "prepare_problems"):
            reader.prepare_problems(rows, admin=True)
        for p in rows:
            answer = reader.get("problem_answers", problem_id=p["id"])
            codes = p.get("knowledge_points") or []
            result.append(
                {
                    **{k: v for k, v in p.items() if k != "knowledge_points"},
                    "knowledge_points": topics.resolve(codes, p.get("subject")),
                    "knowledge_codes": codes,
                    "question_images": images_info(p["question_images"], reader),
                    "answer": {
                        **answer,
                        "images": images_info(answer["images"], reader),
                    },
                    "source": reader.get("problem_sources", id=p["source_id"]),
                }
            )
        return {"items": result, "total": total} if page is not None else result


@app.post("/api/v1/admin/problems")
def create_problem(body: dict, request: Request):
    require_admin(request)
    source = body.get("source", {})
    knowledge_raw = body.get("knowledge_points")
    raw = {
        k: v
        for k, v in body.items()
        if k not in ("source", "knowledge_points", "knowledge_source")
    }
    try:
        p = ProblemRecord.model_validate(raw).model_dump()
    except ValidationError:
        raise HTTPException(400, "请填写有效的稳定 ID、来源和题目信息。")
    if isinstance(knowledge_raw, list) and topics.invalid_codes(
        knowledge_raw, p["subject"]
    ):
        raise HTTPException(400, "知识点标签无效或与该学科不符。")
    if store.get("problems", id=p["id"]):
        raise HTTPException(409, "稳定 ID 已存在，请编辑原题或使用新的 ID。")
    for role, ids in [
        ("question", p["question_images"]),
        ("answer", p["answer"]["images"]),
    ]:
        for aid in ids:
            asset = store.get("media_assets", id=aid)
            if not asset or asset["purpose"] != role:
                raise HTTPException(400, "题干或答案图片用途不匹配。")
    existing_source = store.get("problem_sources", id=p["source_id"])
    if not existing_source:
        if (
            source.get("id") != p["source_id"]
            or not str(source.get("name", "")).strip()
        ):
            raise HTTPException(400, "请填写来源名称与来源 ID。")
        source = {
            k: source.get(k, "")
            for k in (
                "id",
                "name",
                "year",
                "group_name",
                "source_url",
                "rights_note",
                "verified",
            )
        }
        source["year"] = p["year"]
        source["group_name"] = p["group_name"]
        source["verified"] = bool(source["verified"])
    else:
        source = existing_source
    p["manual_revision"] = True
    from .importer import import_manifest

    try:
        result = import_manifest(
            {"schema_version": 1, "sources": [source], "assets": [], "problems": [p]}
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    if isinstance(knowledge_raw, list) and knowledge_raw:
        store.apply_knowledge(
            [
                {
                    "id": p["id"],
                    "knowledge_points": topics.normalize_codes(
                        knowledge_raw, p["subject"]
                    ),
                    "difficulty": None,
                    "knowledge_source": "manual",
                }
            ]
        )
    return result


@app.put("/api/v1/admin/problems/{pid}")
def edit_problem(pid: str, body: dict, request: Request):
    user = require_admin(request)
    p = problem_or_404(pid, True)
    a = store.get("problem_answers", problem_id=pid)
    if body.get("version") != p["version"]:
        raise HTTPException(409, "题目被其他页面修改，请刷新后重试。")
    allowed = {
        "title",
        "subject",
        "type",
        "group_name",
        "year",
        "tags",
        "status",
        "verified",
        "answer_verified",
        "choice_options",
        "multiple",
        "question_images",
        "question_text",
    }
    for k in allowed:
        if k in body:
            p[k] = body[k]
    for k in ("images", "text", "provenance", "correct_options"):
        if k in body.get("answer", {}):
            a[k] = body["answer"][k]
    if p["type"] not in ("blank", "solution", "choice") or p["status"] not in (
        "draft",
        "published",
        "archived",
    ):
        raise HTTPException(400, "题型或状态无效。")
    if (
        not isinstance(p["title"], str)
        or not p["title"].strip()
        or len(p["title"]) > 200
    ):
        raise HTTPException(400, "标题需要 1 至 200 个字符。")
    if not isinstance(p["tags"], list) or any(
        not isinstance(t, str) or len(t) > 60 for t in p["tags"]
    ):
        raise HTTPException(400, "标签格式无效。")
    # A content edit must not silently drop the knowledge tags or the internal
    # difficulty used by weak-point analysis and mock-exam assembly.
    p["difficulty"] = topics.clamp_difficulty(p.get("difficulty")) or None
    if not p["question_images"]:
        raise HTTPException(400, "至少保留一张题干图片。")
    for label, value in (
        ("题面文字", p.get("question_text", "")),
        ("答案文字", a.get("text", "")),
    ):
        if not isinstance(value, str) or len(value) > 50000:
            raise HTTPException(400, f"{label}格式无效，最多 50000 个字符。")
    for role, ids in [("question", p["question_images"]), ("answer", a["images"])]:
        if not isinstance(ids, list) or len(ids) > 20 or len(set(ids)) != len(ids):
            raise HTTPException(400, "图片列表无效。")
        for aid in ids:
            asset = store.get("media_assets", id=aid)
            if not asset or asset["purpose"] != role:
                raise HTTPException(400, "图片用途不匹配。")
    p["grading_mode"] = "choice" if p["type"] == "choice" else "self_assessment"
    if p["type"] == "choice" and (
        not p["choice_options"]
        or not a["correct_options"]
        or not set(a["correct_options"]) <= set(p["choice_options"])
        or (not p["multiple"] and len(a["correct_options"]) != 1)
    ):
        raise HTTPException(400, "请配置有效选择题选项和答案。")
    try:
        # The row also carries knowledge/difficulty metadata that is not part of
        # the import model; validate only the fields the model owns.
        ProblemRecord.model_validate(
            {
                **{k: p[k] for k in ProblemRecord.model_fields if k in p},
                "answer": {k: v for k, v in a.items() if k != "problem_id"},
            }
        )
    except ValidationError:
        raise HTTPException(400, "题目元数据格式无效，请检查年份、标签与选项配置。")
    if p["status"] == "published" and not a["images"]:
        raise HTTPException(400, "请添加参考答案图片后发布。")
    expected = p["version"]
    p["version"] += 1
    p["manual_revision"] = True
    p["updated_at"] = now()
    if hasattr(store, "rpc"):
        store.rpc(
            "save_problem", {"p_problem": p, "p_answer": a, "p_expected": expected}
        )
    else:
        with store.transaction() as tx:
            if tx.get("problems", id=pid)["version"] != expected:
                raise HTTPException(409, "版本冲突，请刷新。")
            tx.put("problems", p)
            tx.put("problem_answers", a)
    store.put(
        "moderation_logs",
        {
            "id": str(uuid4()),
            "actor_id": user["id"],
            "target_id": pid,
            "kind": "problem",
            "action": "edit",
            "reason": "题库维护",
            "created_at": now(),
        },
    )
    return {"ok": True, "version": p["version"]}


class KnowledgeInput(BaseModel):
    knowledge_points: list[str] = Field(default_factory=list, max_length=4)
    difficulty: int | None = Field(default=None, ge=1, le=5)


@app.put("/api/v1/admin/problems/{pid}/knowledge")
def edit_knowledge(pid: str, body: KnowledgeInput, request: Request):
    """人工校正知识点与内部难度，不修改题面、答案与题目版本。"""
    user = require_admin(request)
    p = problem_or_404(pid, True)
    bad = topics.invalid_codes(body.knowledge_points, p["subject"])
    if bad:
        raise HTTPException(
            400, "知识点标签无效或与该学科不符：" + "、".join(bad[:3])
        )
    codes = topics.normalize_codes(body.knowledge_points, p["subject"])
    difficulty = (
        body.difficulty
        if body.difficulty is not None
        else topics.clamp_difficulty(p.get("difficulty"))
    )
    store.apply_knowledge(
        [
            {
                "id": pid,
                "knowledge_points": codes,
                "difficulty": difficulty or None,
                "knowledge_source": "manual",
            }
        ]
    )
    store.put(
        "moderation_logs",
        {
            "id": str(uuid4()),
            "actor_id": user["id"],
            "target_id": pid,
            "kind": "problem",
            "action": "knowledge",
            "reason": "知识点：" + ",".join(codes),
            "created_at": now(),
        },
    )
    return {
        "ok": True,
        "knowledge_points": topics.resolve(codes, p["subject"]),
        "difficulty": difficulty or None,
    }


@app.patch("/api/v1/admin/sources/{sid}")
def edit_source(sid: str, body: dict, request: Request):
    require_admin(request)
    s = store.get("problem_sources", id=sid)
    if not s:
        raise HTTPException(404, "来源不存在。")
    for k in ("source_url", "rights_note", "verified"):
        if k in body:
            s[k] = body[k]
    if s["verified"] and not s["rights_note"].strip():
        raise HTTPException(400, "请填写使用依据。")
    store.put("problem_sources", s)
    return s


@app.post("/api/v1/admin/import")
def admin_import(body: dict, request: Request):
    require_admin(request)
    from .importer import import_manifest

    try:
        return import_manifest(body)
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(400, str(e))


@app.get("/api/v1/admin/export")
def admin_export(request: Request):
    require_admin(request)
    return {
        "schema_version": 1,
        "sources": store.list("problem_sources"),
        "assets": [],
        "problems": [
            {
                **p,
                "answer": {
                    k: v
                    for k, v in store.get("problem_answers", problem_id=p["id"]).items()
                    if k != "problem_id"
                },
            }
            for p in store.list("problems")
        ],
    }


@app.get("/api/v1/admin/moderation")
def moderation(request: Request):
    require_admin(request, True)
    return {
        "solutions": [
            decorate_content(s) for s in store.list("solutions", status="pending")
        ],
        "comments": [
            decorate_content(c) for c in store.list("comments", status="pending")
        ],
    }


@app.patch("/api/v1/admin/moderation/{kind}/{cid}")
def moderate(kind: str, cid: str, body: Decision, request: Request):
    user = require_admin(request, True)
    if kind not in ("solutions", "comments"):
        raise HTTPException(404, "内容类型不存在。")
    with atomic_store(store) as tx:
        row = tx.get(kind, id=cid)
        if not row:
            raise HTTPException(404, "内容不存在。")
        if kind == "solutions" and body.version != row["version"]:
            raise HTTPException(409, "题解已修改，请刷新后审核。")
        row["status"] = body.status
        tx.put(kind, row)
        tx.put(
            "moderation_logs",
            {
                "id": str(uuid4()),
                "actor_id": user["id"],
                "target_id": cid,
                "kind": kind,
                "action": body.status,
                "reason": body.reason,
                "created_at": now(),
            },
        )
        if kind == "comments" and body.status == "approved":
            s = tx.get("solutions", id=row["solution_id"])
            notify(
                s["user_id"], row["user_id"], s["id"], "comment", "comment:" + cid, tx
            )
    return {"ok": True}


@app.get("/api/v1/admin/users")
def admin_users(request: Request):
    require_admin(request)
    return store.list("profiles")


@app.patch("/api/v1/admin/users/{uid}")
def role(uid: str, body: dict, request: Request):
    require_admin(request)
    user = store.get("profiles", id=uid)
    if not user or body.get("role") not in ("user", "moderator", "admin"):
        raise HTTPException(400, "用户或角色无效。")
    user["role"] = body["role"]
    store.put("profiles", user)
    return user


@app.post("/api/v1/problems/{pid}/feedback")
def submit_feedback(pid: str, body: FeedbackInput, request: Request):
    user = current_user(request)
    problem = problem_or_404(pid)
    if body.problem_version > problem["version"]:
        raise HTTPException(409, "题目版本无效，请刷新后重试。")
    detail = body.detail.strip()
    if body.kind == "other" and not detail:
        raise HTTPException(400, "请填写问题说明。")
    row = {
        "id": str(uuid4()),
        "user_id": user["id"],
        "problem_id": pid,
        "problem_version": body.problem_version,
        "kind": body.kind,
        "detail": detail,
        "status": "pending",
        "review_note": "",
        "reviewed_by": None,
        "created_at": now(),
        "reviewed_at": None,
    }
    store.put("problem_feedback", row)
    return {"id": row["id"], "status": row["status"]}


@app.get("/api/v1/admin/feedback")
def admin_feedback(request: Request):
    require_admin(request)
    with read_store(store) as reader:
        result = []
        for row in reader.list("problem_feedback"):
            p = reader.get("problems", id=row["problem_id"])
            reporter = reader.get("profiles", id=row["user_id"])
            reviewer = (
                reader.get("profiles", id=row["reviewed_by"])
                if row["reviewed_by"]
                else None
            )
            result.append(
                {
                    **row,
                    "problem_title": p["title"],
                    "current_version": p["version"],
                    "reporter": reporter["nickname"],
                    "reviewer": reviewer["nickname"] if reviewer else None,
                }
            )
        return sorted(result, key=lambda r: r["created_at"], reverse=True)


@app.patch("/api/v1/admin/feedback/{fid}")
def review_feedback(fid: str, body: FeedbackReview, request: Request):
    user = require_admin(request)
    if hasattr(store, "rpc"):
        try:
            return store.rpc(
                "review_feedback",
                {
                    "p_id": fid,
                    "p_actor": user["id"],
                    "p_status": body.status,
                    "p_note": body.review_note.strip(),
                },
            )
        except httpx.HTTPStatusError as e:
            if "stale feedback" in e.response.text:
                raise HTTPException(409, "反馈已处理，请刷新列表。") from e
            raise
    with atomic_store(store) as tx:
        row = tx.get("problem_feedback", id=fid)
        if not row:
            raise HTTPException(404, "反馈不存在。")
        if row["status"] != "pending":
            raise HTTPException(409, "反馈已处理，请刷新列表。")
        row.update(
            status=body.status,
            review_note=body.review_note.strip(),
            reviewed_by=user["id"],
            reviewed_at=now(),
        )
        tx.put("problem_feedback", row)
        tx.put(
            "moderation_logs",
            {
                "id": str(uuid4()),
                "actor_id": user["id"],
                "target_id": fid,
                "kind": "problem_feedback",
                "action": body.status,
                "reason": row["review_note"],
                "created_at": row["reviewed_at"],
            },
        )
    return {"ok": True}


class AnnouncementInput(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    body: str = Field(min_length=1, max_length=10000)
    published: bool = True
    revision: int | None = Field(default=None, ge=1)


@app.get("/api/v1/mailbox")
def mailbox(request: Request, page: int = Query(default=1, ge=1)):
    user = current_user(request)
    response = outreach.available(lambda: store.announcement_page(user["id"], page, 12))
    # The public inbox never exposes the publishing administrator's account ID.
    for row in response["items"]:
        row.pop("author_id", None)
    return response


@app.put("/api/v1/mailbox/{aid}/read")
def read_announcement(aid: str, request: Request, body: dict):
    user = current_user(request)
    row = outreach.available(lambda: store.get("announcements", id=aid))
    if not row or not row["published"]:
        raise HTTPException(404, "公告不存在。")
    if body.get("revision") != row["revision"]:
        raise HTTPException(409, "公告已更新，请重新打开。")
    outreach.available(
        lambda: store.put(
            "announcement_reads",
            {
                "id": user["id"] + ":" + aid,
                "user_id": user["id"],
                "announcement_id": aid,
                "revision": row["revision"],
            },
        )
    )
    return {"ok": True}


@app.get("/api/v1/admin/announcements")
def admin_announcements(request: Request, page: int = Query(default=1, ge=1)):
    user = require_admin(request)
    return outreach.available(
        lambda: store.announcement_page(user["id"], page, 12, admin=True)
    )


@app.post("/api/v1/admin/announcements")
def publish_announcement(body: AnnouncementInput, request: Request):
    user = require_admin(request)
    return outreach.save_announcement(store, user, body, now())


@app.put("/api/v1/admin/announcements/{aid}")
def update_announcement(aid: str, body: AnnouncementInput, request: Request):
    user = require_admin(request)
    if body.revision is None:
        raise HTTPException(400, "编辑公告需提供版本，请刷新后重试。")
    return outreach.save_announcement(store, user, body, now(), aid)


@app.get("/api/v1/me/invites")
def invites(request: Request):
    user = current_user(request)
    code = outreach.invite_code(store, user["id"], now())
    status = outreach.available(lambda: store.invite_status(user["id"]))
    binding = outreach.available(
        lambda: store.get("invite_registrations", id=user["id"])
    )
    return {
        **status,
        "code": code,
        "required": 2,
        "unlocked": status["confirmed"] >= 2,
        "bound": bool(binding),
        "download_ready": bool(config.RESOURCE_DOWNLOAD_URL),
    }


class InviteInput(BaseModel):
    code: str = Field(min_length=1, max_length=10)


@app.post("/api/v1/me/invites/bind")
def bind_invite(body: InviteInput, request: Request):
    user = current_user(request)
    if not request.state.email_verified:
        raise HTTPException(403, "请先验证注册邮箱，再绑定邀请人。")
    inviter_id = outreach.resolve_inviter(store, body.code)
    if not inviter_id or inviter_id == user["id"]:
        raise HTTPException(400, "不能绑定自己的邀请码。")
    status = outreach.available(
        lambda: store.bind_invite(user["id"], inviter_id, now())
    )
    if status == "conflict":
        raise HTTPException(409, "每个账号只能绑定一位邀请人。")
    return {"ok": True}


@app.get("/api/v1/me/resources")
def invite_resource_link(request: Request, response: Response):
    user = current_user(request)
    status = outreach.available(lambda: store.invite_status(user["id"]))
    if status["confirmed"] < 2:
        raise HTTPException(403, "邀请 2 名用户后解锁下载。")
    response.headers["Cache-Control"] = "private, no-store"
    if not config.RESOURCE_DOWNLOAD_URL.startswith("https://"):
        raise HTTPException(503, "资料下载地址配置无效。")
    return {
        "url": config.RESOURCE_DOWNLOAD_URL,
        "extraction_code": config.RESOURCE_EXTRACTION_CODE,
    }


@app.get("/api/v1/me/resources/download")
def download_invite_resource(request: Request):
    return outreach.download_resource(store, current_user(request))


def exam_section_or_404(sid):
    section = store.get("exam_sections", id=sid)
    paper = (
        store.get("exam_papers", id=section["paper_id"]) if section else None
    )
    if not section or not paper or paper["status"] != "published":
        raise HTTPException(404, "试题不存在或已下架。")
    return section, paper


def exam_questions(section):
    return sorted(
        store.list("exam_questions", section_id=section["id"]),
        key=lambda q: q["order_index"],
    )


def exam_answers(questions):
    wanted = {question["id"] for question in questions}
    return [
        answer
        for answer in store.list("exam_question_answers")
        if answer["question_id"] in wanted
    ]


@app.get("/api/v1/english/catalog")
def english_catalog(request: Request):
    user = current_user(request, False)
    return english.catalog(store, user)


@app.get("/api/v1/english/sections")
def english_sections(
    request: Request,
    level: Literal["", "cet4", "cet6"] = "",
    kind: str = Query(default="", max_length=40),
    year: str = Query(default="", max_length=7),
    q: str = Query(default="", max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=12, ge=1, le=30),
):
    if kind and kind not in english.KINDS:
        raise HTTPException(404, "题型不存在。")
    user = current_user(request, False)
    return english.section_page(
        store,
        user,
        level=level,
        kind=kind,
        year=year,
        q=q,
        page=page,
        page_size=page_size,
    )


@app.get("/api/v1/english/sections/{sid}")
def english_section(sid: str, request: Request):
    section, paper = exam_section_or_404(sid)
    questions = exam_questions(section)
    user = current_user(request, False)
    attempt = (
        store.get("exam_attempts", user_id=user["id"], section_id=sid)
        if user
        else None
    )
    return english.section_detail(
        section, paper, questions, exam_answers(questions), attempt
    )


@app.put("/api/v1/english/sections/{sid}/draft")
def save_english_draft(sid: str, body: ExamAnswers, request: Request):
    user = current_user(request)
    section, paper = exam_section_or_404(sid)
    questions = exam_questions(section)
    try:
        cleaned = english.normalize_answers(body.answers, questions, section["bank"])
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    prior = store.get(
        "exam_attempts", user_id=user["id"], section_id=section["id"]
    )
    if prior and prior["status"] == "submitted":
        raise HTTPException(409, "本组已提交，请先点击“再做一次”再保存草稿。")
    if prior and body.revision is not None and prior["revision"] != body.revision:
        raise HTTPException(409, "本组已在其他页面更新，请刷新后继续。")
    row = english.new_attempt(user, section, questions, [], prior)
    row["answers"] = cleaned
    store.put("exam_attempts", row)
    return english.attempt_payload(row)


@app.post("/api/v1/english/sections/{sid}/submit")
def submit_english_section(sid: str, body: ExamAnswers, request: Request):
    user = current_user(request)
    section, paper = exam_section_or_404(sid)
    questions = exam_questions(section)
    try:
        cleaned = english.normalize_answers(body.answers, questions, section["bank"])
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    prior = store.get(
        "exam_attempts", user_id=user["id"], section_id=section["id"]
    )
    if prior and body.revision is not None and prior["revision"] != body.revision:
        raise HTTPException(409, "本组已在其他页面更新，请刷新后继续。")
    retake = bool(prior and prior["status"] == "submitted")
    row = prior or english.new_attempt(user, section, questions, [], prior)
    row["answers"] = cleaned
    answer_rows = exam_answers(questions)
    graded = english.apply_submission(row, questions, answer_rows, retake=retake)
    store.put("exam_attempts", row)
    payload = english.section_detail(
        section, paper, questions, answer_rows, row
    )
    payload["result"] = graded
    return payload


@app.post("/api/v1/english/sections/{sid}/retry")
def retry_english_section(sid: str, request: Request):
    user = current_user(request)
    section, paper = exam_section_or_404(sid)
    questions = exam_questions(section)
    prior = store.get(
        "exam_attempts", user_id=user["id"], section_id=section["id"]
    )
    if not prior or prior["status"] != "submitted":
        raise HTTPException(409, "本组还没有提交记录。")
    row = english.new_attempt(user, section, questions, [], prior)
    row["attempt_no"] = (prior.get("attempt_no") or 1) + 1
    store.put("exam_attempts", row)
    return english.section_detail(
        section, paper, questions, exam_answers(questions), row
    )


@app.get("/api/v1/english/attempts")
def english_attempts(request: Request, page: int = Query(default=1, ge=1)):
    user = current_user(request)
    page_size = 20
    rows = [
        attempt
        for attempt in store.list("exam_attempts", user_id=user["id"])
        if attempt["status"] == "submitted"
    ]
    rows.sort(key=lambda row: row.get("submitted_at") or "", reverse=True)
    total = len(rows)
    start = (page - 1) * page_size
    sections = {s["id"]: s for s in store.list("exam_sections")}
    papers = {p["id"]: p for p in store.list("exam_papers")}
    items = []
    for attempt in rows[start : start + page_size]:
        section = sections.get(attempt["section_id"])
        paper = papers.get(section["paper_id"]) if section else None
        if not section or not paper or paper["status"] != "published":
            continue
        item = english.section_summary(section, paper, attempt)
        item["progress"] = english.public_attempt(attempt)
        items.append(item)
    return {"total": total, "page": page, "page_size": page_size, "items": items}


@app.get("/api/v1/english/audio/{pid}")
def english_audio(pid: str):
    paper = store.get("exam_papers", id=pid)
    if not paper or paper["status"] != "published" or not paper["audio_asset_id"]:
        raise HTTPException(404, "听力音频不存在。")
    asset = store.get("media_assets", id=paper["audio_asset_id"])
    if not asset or asset.get("purpose") != "exam_audio":
        raise HTTPException(404, "听力音频不存在。")
    if config.MODE == "supabase":
        data = store.request(
            "POST",
            f"/storage/v1/object/sign/{config.BUCKET}/{asset['path']}",
            json={"expiresIn": 3600},
        )
        return RedirectResponse(config.SB_URL + "/storage/v1" + data["signedURL"])
    path = config.ROOT / "data" / "assets" / asset["path"]
    if not path.is_file():
        raise HTTPException(404, "听力音频文件缺失，请联系管理员。")
    return FileResponse(
        path,
        media_type=asset["content_type"],
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/api/v1/survival/overview")
def survival_overview(request: Request):
    user = current_user(request, False)
    if user:
        ai.bind_user(user["id"])
    try:
        return survival.overview(user, store)
    finally:
        ai.clear_user()


@app.post("/api/v1/survival/runs")
def survival_start(body: SurvivalStartInput, request: Request):
    user = current_user(request)
    return survival.start_run(user, body.mode, body.track_id, body.filters, store)


@app.get("/api/v1/survival/runs/active")
def survival_active(request: Request):
    user = current_user(request)
    return survival.get_active(user, store)


@app.post("/api/v1/survival/runs/{run_id}/submit")
def survival_submit(run_id: str, body: SurvivalSubmitInput, request: Request):
    user = current_user(request)
    ai.bind_user(user["id"])
    try:
        return survival.submit_item(
            user,
            run_id,
            body.seq,
            body.selected_options,
            body.text,
            body.image_ids,
            body.give_up,
            store,
        )
    finally:
        ai.clear_user()


@app.post("/api/v1/survival/runs/{run_id}/next")
def survival_next(run_id: str, request: Request):
    user = current_user(request)
    return survival.next_item(user, run_id, store)


@app.post("/api/v1/survival/runs/{run_id}/abandon")
def survival_abandon(run_id: str, request: Request):
    user = current_user(request)
    return survival.abandon_run(user, run_id, store)


@app.get("/api/v1/survival/runs/{run_id}")
def survival_detail(run_id: str, request: Request):
    user = current_user(request)
    return survival.get_run_detail(user, run_id, store)


@app.get("/api/v1/survival/leaderboard")
def survival_leaderboard(
    request: Request,
    track_id: str = "all-math",
    period: Literal["week", "month", "all"] = "week",
):
    user = current_user(request, False)
    return survival.leaderboard(user, track_id, period, store)


# Built SPA is served by FastAPI for one-command local use. API routes stay first.
dist = config.ROOT / "frontend/dist"
if dist.exists():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "接口不存在。")
        if path in {"favicon.svg", "favicon.ico", "apple-touch-icon.png"}:
            return FileResponse(dist / path)
        return FileResponse(dist / "index.html")
