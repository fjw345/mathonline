"""在 C01 四六级真题目录中发现可导入的整套试卷。"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_ROOT = Path(
    r"E:\GitRepo\local\四六级真题\C01 大学英语四六级\大学生英语四六级"
)
SESSION_RE = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*CET\s*([46])", re.I)
SET_RE = re.compile(r"第\s*([一二三123])\s*套")
CN_NUM = {"一": 1, "二": 2, "三": 3, "1": 1, "2": 2, "3": 3}
CN_LABEL = {1: "第一套", 2: "第二套", 3: "第三套"}
LEVEL_LABEL = {"cet4": "大学英语四级", "cet6": "大学英语六级"}
LEVEL_DIR = {"cet4": ("四级真题", "四级真题"), "cet6": ("六级真题", "六级真题")}


@dataclass(frozen=True)
class PaperSource:
    id: str
    level: str
    exam_date: str
    paper_no: int
    title: str
    question_pdf: str
    analysis_pdf: str
    audio: str
    source_note: str
    audio_note: str = ""

    def as_dict(self):
        return asdict(self)


def _set_number(name: str) -> int | None:
    match = SET_RE.search(name)
    return CN_NUM.get(match.group(1)) if match else None


def _is_analysis(name: str) -> bool:
    if not name.lower().endswith(".pdf"):
        return False
    if "听力原文" in name or "译文" in name:
        return False
    return any(word in name for word in ("解析", "详解", "答案"))


def _is_question(name: str) -> bool:
    if not name.lower().endswith(".pdf"):
        return False
    if any(word in name for word in ("解析", "详解", "答案", "译文", "听力原文")):
        return False
    return any(word in name for word in ("真题", "原题", "试题"))


def _prefer_question(path: Path):
    name = path.name
    return (
        0 if "可复制" in name else 1,
        0 if "推荐" in str(path.parent) else 1,
        len(name),
    )


def _prefer_analysis(path: Path):
    name = path.name
    return (
        0 if "解析" in name else 1,
        -path.stat().st_size,
    )


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def discover(root=None, sessions=(), levels=("cet4", "cet6")):
    root = Path(root or os.getenv("ENGLISH_EXAM_ROOT") or DEFAULT_ROOT)
    wanted = set(sessions)
    papers = []
    skipped = []
    for level in levels:
        base = root.joinpath(*LEVEL_DIR[level])
        if not base.is_dir():
            continue
        for folder in sorted(base.iterdir()):
            if not folder.is_dir():
                continue
            match = SESSION_RE.search(folder.name)
            if not match:
                continue
            year, month, level_no = int(match.group(1)), int(match.group(2)), match.group(3)
            exam_date = f"{year}-{month:02d}"
            if wanted and exam_date not in wanted:
                continue
            if f"cet{level_no}" != level:
                continue
            files = [path for path in folder.rglob("*") if path.is_file()]
            by_set = {}
            for path in files:
                name = path.name
                if path.suffix.lower() == ".mp3" and "听力" in name:
                    number = _set_number(name)
                    if number:
                        by_set.setdefault(number, {}).setdefault("audio", []).append(path)
                elif _is_analysis(name):
                    number = _set_number(name)
                    if number:
                        by_set.setdefault(number, {}).setdefault("analysis", []).append(path)
                elif _is_question(name):
                    number = _set_number(name)
                    if number:
                        by_set.setdefault(number, {}).setdefault("question", []).append(path)
            for number in sorted(by_set):
                group = by_set[number]
                questions = sorted(group.get("question", []), key=_prefer_question)
                analyses = sorted(group.get("analysis", []), key=_prefer_analysis)
                if not questions or not analyses:
                    skipped.append(
                        f"{folder.name} 第{number}套：缺少真题或解析 PDF"
                    )
                    continue
                audio_list = sorted(group.get("audio", []))
                audio_note = ""
                audio = audio_list[0] if audio_list else None
                if audio is None and 2 in by_set and by_set[2].get("audio"):
                    audio = sorted(by_set[2]["audio"])[0]
                    audio_note = "官方未单独提供本套听力，复用第二套音频"
                if audio is None:
                    skipped.append(f"{folder.name} 第{number}套：缺少听力音频")
                papers.append(
                    PaperSource(
                        id=f"{level}-{exam_date}-p{number}",
                        level=level,
                        exam_date=exam_date,
                        paper_no=number,
                        title=(
                            f"{year}年{month}月{LEVEL_LABEL[level]}真题"
                            f"（{CN_LABEL[number]}）"
                        ),
                        question_pdf=str(questions[0]),
                        analysis_pdf=str(analyses[0]),
                        audio=str(audio) if audio else "",
                        source_note=(
                            f"{_relative(root, questions[0])} | "
                            f"{_relative(root, analyses[0])}"
                        ),
                        audio_note=audio_note,
                    )
                )
    papers.sort(key=lambda item: (item.exam_date, item.level, item.paper_no), reverse=True)
    return papers, skipped
