"""OpenAI 兼容模型的统一调用入口。

判分、学情分析、考试预测和生题共用请求级模型配置；失败抛 AIUnavailable，
由上层降级而不是编造结果。
"""

import json
import logging
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar

import httpx

from . import config, user_ai

_FENCE = re.compile(r"^" + chr(96) * 3 + r"[A-Za-z0-9_-]*\s*")


class AIUnavailable(Exception):
    """模型未配置、请求失败或输出不可解析。"""


class AIOutputError(AIUnavailable):
    """模型有响应但不是期望的 JSON。"""


class _UserKey:
    """请求级用户密钥：首次用到时才解密，同一请求内只读一次。"""

    def __init__(self, user_id):
        self.user_id = user_id
        self._loaded = False
        self._key = None
        self.settings = None
        self._reason = ""

    def _load(self):
        if self._loaded:
            return
        self._loaded = True
        try:
            self.settings = user_ai.load_settings(self.user_id)
            self._key = (self.settings or {}).get("api_key")
        except user_ai.KeyUnavailable as exc:
            self._reason = str(exc)
        except Exception:
            self._reason = "API 密钥读取失败，请重新保存。"

    def key(self):
        self._load()
        return self._key

    def available(self):
        self._load()
        return bool(self._key)

    def reason(self):
        self._load()
        return self._reason


_USER_KEY = ContextVar("mathonline_user_ai_key", default=None)
_FORCE_PUBLIC = ContextVar("mathonline_force_public", default=False)


def public_enabled():
    """公共模型是否可用：需同时配置接口/模型与允许使用服务端密钥。"""
    return bool(config.AI_ALLOW_SERVER_KEY and config.AI_ENABLED)


def public_vision_enabled():
    """公共视觉模型是否可用：需开启服务端密钥并配齐视觉接口、密钥与模型。"""
    return bool(
        config.AI_ALLOW_SERVER_KEY
        and config.AI_VISION_BASE_URL
        and config.AI_VISION_API_KEY
        and config.AI_VISION_MODEL
    )


def public_reason():
    if not config.AI_ENABLED:
        return "公共 AI 未配置。"
    if not config.AI_ALLOW_SERVER_KEY:
        return "公共 AI 未开启。"
    return ""


@contextmanager
def use_public_model():
    """在作用域内强制走服务端公共模型，屏蔽用户自带密钥。"""
    token = _FORCE_PUBLIC.set(True)
    try:
        yield
    finally:
        _FORCE_PUBLIC.reset(token)


def bind_user(user_id):
    """登录用户请求开始时绑定；未配置密钥时返回明确的降级原因。"""
    _USER_KEY.set(_UserKey(user_id))


def clear_user():
    _USER_KEY.set(None)


def model_ready():
    """端点与模型名可用；不代表某个用户已配置密钥。"""
    return bool(base_endpoint() and model_name())


def personal_settings():
    if _FORCE_PUBLIC.get():
        return None
    current = _USER_KEY.get()
    if current is None:
        return None
    current._load()
    return current.settings


def base_endpoint():
    settings = personal_settings()
    if settings and settings.get("provider"):
        return user_ai.PROVIDERS[settings["provider"]]
    return config.AI_BASE_URL


def model_name(role="text"):
    settings = personal_settings()
    if settings and settings.get("model"):
        if role == "vision":
            return settings.get("vision_model", "")
        return settings["model"]
    return {
        "text": config.AI_MODEL,
        "blueprint": config.AI_BLUEPRINT_MODEL,
        "variant": config.AI_VARIANT_MODEL,
        "vision": config.AI_VISION_MODEL,
    }[role]


def vision_settings():
    if _FORCE_PUBLIC.get():
        if public_vision_enabled():
            return (
                config.AI_VISION_BASE_URL,
                config.AI_VISION_API_KEY,
                config.AI_VISION_MODEL,
            )
        return "", "", ""
    settings = personal_settings()
    if settings and settings.get("vision_model"):
        return base_endpoint(), settings["api_key"], settings["vision_model"]
    # A separate public vision service may be used without sharing its key.
    if config.AI_ALLOW_SERVER_KEY and config.AI_VISION_API_KEY:
        return config.AI_VISION_BASE_URL, config.AI_VISION_API_KEY, config.AI_VISION_MODEL
    if settings and not settings.get("provider"):
        return config.AI_VISION_BASE_URL, settings["api_key"], config.AI_VISION_MODEL
    return "", "", ""


def enabled():
    if _FORCE_PUBLIC.get():
        return public_enabled()
    current = _USER_KEY.get()
    if current is not None:
        if not model_ready():
            return False
        if current.available():
            return True
        return bool(config.AI_ALLOW_SERVER_KEY and config.AI_ENABLED)
    return bool(config.AI_ENABLED)


def reason():
    if _FORCE_PUBLIC.get():
        return public_reason()
    current = _USER_KEY.get()
    if current is not None:
        if not model_ready():
            return "服务端未配置 AI 接口或模型。"
        if current.available():
            return ""
        if config.AI_ALLOW_SERVER_KEY and config.AI_ENABLED:
            return ""
        return current.reason() or "公共 AI 暂不可用，可在「我的学习 → AI 设置」配置自己的模型。"
    if not config.AI_ENABLED:
        return "AI 未配置。"
    return ""


def resolve_key(explicit=None):
    """按优先级返回密钥：显式参数、当前用户密钥、允许时的服务端密钥。"""
    if explicit:
        return explicit
    if _FORCE_PUBLIC.get():
        if public_enabled() and config.AI_API_KEY:
            return config.AI_API_KEY
        raise AIUnavailable(public_reason())
    current = _USER_KEY.get()
    if current is not None and current.available():
        return current.key()
    if config.AI_ALLOW_SERVER_KEY and config.AI_API_KEY:
        return config.AI_API_KEY
    raise AIUnavailable(reason())


def chat(
    messages,
    *,
    temperature=0,
    timeout=None,
    max_tokens=1800,
    retries=2,
    model=None,
    json_mode=True,
    base_url=None,
    api_key=None,
):
    """单次对话补全；失败按退避重试，仍失败抛 AIUnavailable。

    `json_mode=False` 用于图片转写等纯文本输出；`base_url`/`api_key` 允许
    视觉模型使用与文本模型不同的兼容端点（例如文本走云端、图片走本地视觉模型）。
    """
    if not (base_url and api_key and model) and not enabled():
        raise AIUnavailable(reason() or "AI 未配置")
    key = resolve_key(api_key)
    body = {
        "model": model or model_name(),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    # JSON support is per request; one provider's failure must not affect others.
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if config.AI_REASONING_EFFORT and not personal_settings() and not base_url:
        body["reasoning_effort"] = config.AI_REASONING_EFFORT
    if re.match(r"^(gpt-5|o[134])", body["model"]):
        body.pop("temperature", None)
        body["max_completion_tokens"] = body.pop("max_tokens")
    last_error = ""
    attempt = 0
    while attempt <= retries:
        try:
            response = httpx.post(
                (base_url or base_endpoint()) + "/chat/completions",
                headers={
                    "Authorization": "Bearer " + key,
                    "Content-Type": "application/json",
                },
                json=body,
                timeout=timeout or config.AI_TIMEOUT,
            )
        except Exception as exc:  # 网络错误与超时
            last_error = type(exc).__name__
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                attempt += 1
                continue
            raise AIUnavailable("模型服务请求失败：" + last_error) from exc
        if response.status_code == 400 and "response_format" in body:
            # 并非所有兼容实现都支持 JSON 模式；去掉后重试一次，不改变提示词。
            body.pop("response_format", None)
            continue
        if response.status_code in (429, 500, 502, 503, 504) and attempt < retries:
            last_error = "模型服务返回状态码 " + str(response.status_code)
            time.sleep(1.2 * (attempt + 1))
            attempt += 1
            continue
        if response.status_code >= 400:
            logging.getLogger("mathonline").error(
                "AI request failed with %s", response.status_code
            )
            guidance = {
                400: "模型请求被拒绝，请核对模型名称与接口兼容性。",
                401: "模型 API 密钥无效，请核对对应服务商的密钥。",
                402: "模型账户余额或额度不足。",
                403: "模型访问被拒绝，请检查令牌的模型权限。",
                404: "模型接口或模型不存在，请核对 AI_BASE_URL（兼容接口通常以 /v1 结尾）与模型名称。",
                429: "模型调用限流或额度不足，请稍后重试并检查额度。",
            }
            raise AIUnavailable(
                "模型服务返回 HTTP " + str(response.status_code) + "："
                + guidance.get(response.status_code, "服务暂不可用，请稍后重试。")
            )
        try:
            payload = response.json()
            message = payload["choices"][0]["message"]
            content = message.get("content")
            reasoning = message.get("reasoning_content") or ""
        except ValueError as exc:
            raise AIUnavailable(
                "模型接口未返回 JSON，请检查 AI_BASE_URL 是否填成了网站地址（兼容接口通常以 /v1 结尾）。"
            ) from exc
        except (KeyError, IndexError, TypeError) as exc:
            raise AIUnavailable("模型服务响应缺少正文，请检查接口是否兼容 Chat Completions。") from exc
        if not content and reasoning and attempt < retries and max_tokens < 8000:
            # 思考型模型可能把预算全花在推理上；加预算重试一次，而不是当作不可用。
            budget_key = "max_completion_tokens" if "max_completion_tokens" in body else "max_tokens"
            body[budget_key] = min(8000, max(2400, max_tokens * 3))
            last_error = "模型只返回了推理内容"
            attempt += 1
            continue
        if not isinstance(content, str) or not content.strip():
            raise AIUnavailable("模型返回内容为空")
        return content
    raise AIUnavailable(last_error or "模型服务暂不可用")


_LATEX_ESCAPES = (
    r"\frac",
    r"\forall",
    r"\beta",
    r"\nabla",
    r"\neq",
    r"\theta",
    r"\times",
    r"\tan",
    r"\text",
    r"\right",
    r"\rho",
    r"\vec",
    r"\tau",
    r"\theta",
    r"\xi",
    r"\nu",
)


def json_object(raw):
    """从模型输出中取出 JSON 对象；允许 Markdown 围栏与前后缀说明。

    模型写 LaTeX 时常把反斜杠写成单反斜杠：`\\frac` 里的 `\\f` 在 JSON 中会被
    解析成换页符，`\\neq` 会被解析成换行，导致公式悄悄损坏。检测到常见公式
    命令时改用「只保留 \\\" 与 \\\\ 转义」的修复版本，保住 LaTeX 原样。
    """
    text = (raw or "").strip()
    if text.startswith(chr(96) * 3):
        text = _FENCE.sub("", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise AIOutputError("模型输出不是 JSON 对象")
    candidate = text[start : end + 1]
    repaired = _repair_json(candidate)
    risky = any(sequence in candidate for sequence in _LATEX_ESCAPES)
    for value in ((repaired, candidate) if risky else (candidate, repaired)):
        try:
            payload = json.loads(value)
        except ValueError:
            continue
        if isinstance(payload, dict) and not _has_control(payload):
            return payload
    raise AIOutputError("模型输出不是合法 JSON")


def _repair_json(text):
    """修复两类常见模型输出问题：LaTeX 反斜杠与尾随逗号。"""
    return re.sub(r",(\s*[}\]])", r"\1", _escape_backslashes(text))


def _escape_backslashes(text):
    """只把 `\\"` 与 `\\\\` 当成 JSON 转义，其余反斜杠按字面保留。"""
    result = []
    index = 0
    in_string = False
    while index < len(text):
        char = text[index]
        if char == '"':
            in_string = not in_string
            result.append(char)
        elif char == "\\" and in_string:
            following = text[index + 1] if index + 1 < len(text) else ""
            if following in '"\\':
                result.append(char + following)
                index += 2
                continue
            result.append("\\\\")
        else:
            result.append(char)
        index += 1
    return "".join(result)


def _has_control(payload):
    stack = [payload]
    while stack:
        value = stack.pop()
        if isinstance(value, str):
            if any(ord(char) < 32 and char not in "\n\t" for char in value):
                return True
        elif isinstance(value, dict):
            stack.extend(value.values())
        elif isinstance(value, list):
            stack.extend(value)
    return False


def complete_json(messages, **kwargs):
    return json_object(chat(messages, **kwargs))


def parse_list(value):
    """模型偶尔把数组写成 JSON 字符串；统一转成 list。"""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return value if isinstance(value, list) else []


def clean_text(value, limit):
    text = value.strip() if isinstance(value, str) else ""
    return text[:limit]


def clip(text, limit):
    value = (text or "").strip()
    if len(value) <= limit:
        return value
    return value[:limit] + "……（已截断）"
