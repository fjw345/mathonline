"""调用 WSL 中的 MinerU，按内容哈希缓存 OCR 结果。"""

from __future__ import annotations

import hashlib
import json
import shlex
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "output" / "english-ocr"
MINERU = "/home/aaa/.local/bin/mineru"


def wsl_path(path) -> str:
    resolved = Path(path).resolve()
    if resolved.drive:
        drive = resolved.drive[0].lower()
        return "/mnt/" + drive + resolved.as_posix()[2:]
    return resolved.as_posix()


def file_sha256(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(command: str, timeout=2400):
    return subprocess.run(
        ["wsl", "bash", "-lc", command],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _cache_file(path, tier):
    digest = file_sha256(path)
    CACHE.mkdir(parents=True, exist_ok=True)
    return CACHE / f"{digest}-{tier}.json"


def is_cached(path, tier="basic"):
    cache_file = _cache_file(path, tier)
    if not cache_file.is_file():
        return False
    try:
        return bool(
            json.loads(cache_file.read_text(encoding="utf-8")).get("content")
        )
    except (ValueError, OSError):
        return False


def _server_status():
    result = _run(
        'export HOME=/home/aaa; export PATH="/home/aaa/.local/bin:$PATH"; '
        "mineru server status --json",
        timeout=60,
    )
    if result.returncode != 0:
        return {}
    try:
        return json.loads(result.stdout)
    except ValueError:
        return {}


def restart(timeout=180):
    """Restart the parser so a long batch starts from a clean heap.

    The standard 1.2B model and the document index both stay resident; after a
    few dense scans the 7 GB WSL VM starts swapping. Restarting between papers
    costs a few seconds and keeps every parse deterministic.
    """
    status = _server_status()
    action = "restart" if status.get("running") else "start"
    _run(
        'export HOME=/home/aaa; export PATH="/home/aaa/.local/bin:$PATH"; '
        f"mineru server {action} >/dev/null 2>&1 || true",
        timeout=timeout,
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = _server_status()
        local = (status.get("parse_server") or {}).get("local") or {}
        if status.get("running") and local.get("healthy"):
            return True
        time.sleep(2)
    return False


def parse_pdf(path, tier="basic", force=False, pages="all"):
    """Return the markdown content of a PDF parsed by MinerU.

    Results are cached by file content, so re-running the builder is cheap and
    the PDF can move on disk without invalidating the cache.
    """
    source = Path(path).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    digest = file_sha256(source)
    CACHE.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE / f"{digest}-{tier}.json"
    if cache_file.is_file() and not force:
        data = json.loads(cache_file.read_text(encoding="utf-8"))
        return data["content"]
    command = (
        'export HOME=/home/aaa; export PATH="/home/aaa/.local/bin:$PATH"; '
        f"{MINERU} parse {shlex.quote(wsl_path(source))} --tier {tier} "
        f"--pages {pages} --limit 200000 --wait 1800 --json"
    )
    result = _run(command)
    if result.returncode != 0:
        # One clean restart usually recovers a parser that was killed by the
        # WSL memory limit; retrying the same command is idempotent.
        restart()
        result = _run(command)
    if result.returncode != 0:
        raise RuntimeError(
            "MinerU 解析失败：%s\n%s" % (source.name, result.stderr[-2000:])
        )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            "MinerU 没有返回 JSON：%s\n%s" % (source.name, result.stdout[:1000])
        ) from exc
    if payload.get("error"):
        raise RuntimeError(
            "MinerU 解析失败：%s %s"
            % (payload["error"].get("code"), payload["error"].get("message"))
        )
    content = (payload.get("content") or {}).get("content")
    if not content:
        raise RuntimeError("MinerU 没有返回正文：%s" % source.name)
    cache_file.write_text(
        json.dumps(
            {
                "source": str(source),
                "sha256": digest,
                "tier": tier,
                "content": content,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return content
