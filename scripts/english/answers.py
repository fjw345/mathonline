"""从解析 PDF 的 OCR 文本提取答案、解析、听力原文和参考范文。"""

from __future__ import annotations

import re

from .paper import split_parts
from .text import (
    clean_line,
    english_stem,
    find_answer,
    normalize_markdown,
    question_blocks,
    split_options,
)

NOISE_RE = re.compile(
    r"^(·?\s*(答案详解|听力原文|定位解析|答案解析|解析|参考范文&点评|参考译文|"
    r"亮点词汇|写作句型|译点精析|范文译文|审题)\s*·?)$"
)
HEADING_RE = re.compile(
    r"^(#+\s*)?(News Report|Conversation|Passages?|Section|Part)\b", re.I
)
TABLE_TAG_RE = re.compile(r"</?(?:table|tr|td|th|thead|tbody)[^>]*>", re.I)


def _expand_tables(lines):
    """Flatten OCR ``<table>`` rows into lines question_blocks can match.

    2026-06 and some newer answer books put each question and its four
    options inside one HTML table row; without this the block scanner never
    sees a line that starts with the question number.
    """
    expanded = []
    for line in lines:
        if "<table" not in line.lower():
            expanded.append(line)
            continue
        text = re.sub(r"<br\s*/?>", "\n", line, flags=re.I)
        text = re.sub(r"</t[dh]>", " ", text, flags=re.I)
        text = re.sub(r"</tr>", "\n", text, flags=re.I)
        text = TABLE_TAG_RE.sub("", text)
        expanded.extend(text.splitlines())
    return expanded


def _is_noise(line: str) -> bool:
    line = line.strip()
    if not line:
        return False
    if line.startswith("![Image block]"):
        return True
    if NOISE_RE.match(line):
        return True
    if HEADING_RE.match(line):
        return True
    return False


def _clean_explanation(text: str) -> str:
    lines = []
    for raw in text.splitlines():
        line = clean_line(raw)
        if not line:
            continue
        # A new section/transcript heading means the explanation is over.
        if _is_noise(line) or HEADING_RE.match(line) or line.startswith("![Image block]"):
            if lines:
                break
            continue
        lines.append(line)
    return re.sub(r"\n{2,}", "\n\n", "\n".join(lines)).strip()


def _paragraphs(text: str):
    return [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]


def _block_explanation(raw: str) -> str:
    """Drop the stem/options paragraph, keep the explanation paragraphs."""
    marker = re.search(r"(答案解析|解析|答案详解)", raw)
    if marker:
        body = raw[marker.end() :].lstrip(" :：\n")
        return _clean_explanation(body)
    paragraphs = _paragraphs(raw)
    for index, paragraph in enumerate(paragraphs):
        if re.match(r"(根据题干|定位|解析|答案)", paragraph):
            return _clean_explanation("\n\n".join(paragraphs[index:]))
    if len(paragraphs) <= 1:
        return ""
    body = "\n\n".join(paragraphs[1:])
    for marker in ("根据题干", "定位解析", "解析"):
        position = body.find(marker)
        if position >= 0:
            body = body[position:]
            break
    return _clean_explanation(body)


def _block_stem(raw: str) -> str:
    stem, _ = split_options(raw, "ABCDEFGHIJKLMNO")
    stem = re.sub(r"^\s*\d{1,2}\s*[.．、]\s*", "", stem)
    return english_stem(stem)


def parse_answer_blocks(lines, low, high, allowed="ABCDEFGHIJKLMNO"):
    """Return {number: answer info} for one part of the analysis PDF."""
    text = "\n".join(_expand_tables(lines))
    blocks = question_blocks(text.splitlines(), low, high)
    result = {}
    for number, raw in blocks.items():
        letter, ambiguous = find_answer(raw, allowed)
        if not letter:
            heading = re.match(
                r"^\s*(?:#{1,6}\s*)?\d{1,2}\s*[.．、]\s*([A-Z])\)", raw
            )
            if heading:
                letter = heading.group(1)
                ambiguous = False
        result[number] = {
            "answer": letter,
            "ambiguous": ambiguous,
            "stem": _block_stem(raw),
            "explanation": _block_explanation(raw),
        }
    return result


def _inline_answers(lines, low, high):
    """Map ``解析答案为B)。句[3]`` style lines by their bracketed number.

    Some 2026-06 answer books group transcripts and explanations out of
    numeric order, so block position alone assigns an answer to the wrong
    question.
    """
    result = {}
    for line in lines:
        text = clean_line(line)
        if "句[" not in text:
            continue
        numbers = re.findall(r"句\[(\d+)", text)
        if not numbers:
            continue
        number = int(numbers[0])
        if not low <= number <= high:
            continue
        letter = ""
        match = re.search(r"解析答案为\s*\$?\s*([A-D])", text)
        if match:
            letter = match.group(1)
        else:
            match = re.search(r"([A-D])\)\s*项为正确答案", text)
            if match:
                letter = match.group(1)
        if letter:
            result[number] = {"answer": letter, "explanation": text}
    return result


def _section_transcripts(lines):
    """Collect 听力原文 text per Section A/B/C of the analysis.

    Scan OCR usually loses the section letter (``## Section`` only), so the
    third section follows the second by position.
    """
    transcripts = {}
    letters = ["A", "B", "C"]
    section_index = 0
    letter = "A"
    collecting = False
    buffer = []
    for line in lines:
        stripped = clean_line(line)
        if re.match(r"^#*\s*Section\b", stripped, re.I):
            if buffer:
                transcripts.setdefault(letter, []).append("\n".join(buffer).strip())
                buffer = []
            letter = letters[min(section_index, len(letters) - 1)]
            section_index += 1
            collecting = False
            continue
        if "听力原文" in stripped:
            if buffer:
                transcripts.setdefault(letter, []).append("\n".join(buffer).strip())
            buffer = []
            collecting = True
            continue
        if "答案详解" in stripped:
            if buffer:
                transcripts.setdefault(letter, []).append("\n".join(buffer).strip())
                buffer = []
            collecting = False
            continue
        if collecting:
            if stripped and not stripped.startswith("![Image block]"):
                buffer.append(stripped)
    if buffer:
        transcripts.setdefault(letter, []).append("\n".join(buffer).strip())
    return {
        key: "\n\n".join(value).strip() for key, value in transcripts.items()
    }


def _english_paragraphs(text):
    paragraphs = []
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        if block.startswith("![Image block]") or NOISE_RE.match(block):
            continue
        if re.match(r"^\d+\s+[\u4e00-\u9fff]", block):
            continue
        cjk = len(re.findall(r"[\u4e00-\u9fff]", block))
        if cjk > max(6, len(block) * 0.15):
            continue
        cleaned = re.sub(r"\s*·\s*$", "", block).strip()
        # Writing samples carry superscript comment numbers (…dimensions.3).
        cleaned = re.sub(r"(?<=[.!?\"”])\s*\d+\s*$", "", cleaned).strip()
        if cleaned:
            paragraphs.append(re.sub(r"\s+", " ", cleaned))
    return "\n\n".join(paragraphs)


def _table_translation(lines):
    """Pick the high-level reference translation from a two-column table."""
    for label in ("高配版", "低配版"):
        for line in lines:
            stripped = line.strip()
            if not stripped.startswith("|") or label not in stripped:
                continue
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            for index, cell in enumerate(cells):
                if cell == label and index + 1 < len(cells):
                    text = " ".join(cells[index + 1 :]).strip()
                    if len(text) > 80:
                        return text
    return ""


def _reference(lines, start_words, stop_words):
    text = "\n".join(lines)
    start = None
    for word in start_words:
        position = text.find(word)
        if position >= 0 and (start is None or position < start):
            start = position
    if start is None:
        return ""
    start = text.find("\n", start)
    if start < 0:
        return ""
    end = len(text)
    for word in stop_words:
        position = text.find(word, start)
        if position >= 0:
            end = min(end, position)
    body = text[start:end]
    # Drop markdown headings but keep the essay title as a paragraph.
    body = re.sub(r"^#{1,6}\s*", "", body, flags=re.M)
    return _english_paragraphs(body)


def parse_analysis(text, meta=None):
    markdown = normalize_markdown(text, meta)
    parts = split_parts(markdown)
    answers = {}
    transcripts = {}
    writing = ""
    translation = ""
    warnings = []
    for part in parts:
        if part["kind"] == "listening":
            parsed = parse_answer_blocks(part["lines"], 1, 25)
            for number, info in _inline_answers(part["lines"], 1, 25).items():
                entry = parsed.setdefault(number, {})
                entry["answer"] = info["answer"]
                entry["ambiguous"] = False
                entry.setdefault("explanation", info["explanation"])
            answers.update(parsed)
            transcripts = _section_transcripts(part["lines"])
        elif part["kind"] == "reading":
            answers.update(
                parse_answer_blocks(
                    part["lines"], 26, 55, "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                )
            )
        elif part["kind"] == "writing":
            writing = _reference(
                part["lines"],
                ("参考范文", "参考范文&点评"),
                ("范文译文", "亮点词汇", "写作句型"),
            )
        elif part["kind"] == "translation":
            translation = _reference(
                part["lines"], ("参考译文",), ("译点精析",)
            )
            if not translation:
                translation = _table_translation(part["lines"])
    missing = [number for number in range(1, 56) if not answers.get(number, {}).get("answer")]
    ambiguous = [
        number
        for number, info in answers.items()
        if info.get("ambiguous") and info.get("answer")
    ]
    if missing:
        warnings.append("未识别答案：" + ",".join(map(str, missing)))
    if ambiguous:
        warnings.append("答案需复核：" + ",".join(map(str, sorted(ambiguous))))
    return {
        "answers": answers,
        "transcripts": transcripts,
        "writing": writing,
        "translation": translation,
        "warnings": warnings,
        "missing": missing,
        "ambiguous": sorted(ambiguous),
    }
