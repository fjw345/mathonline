"""英语试卷 OCR 文本的清洗与切分工具（仅构建期使用）。"""

from __future__ import annotations

import re

PAGE_RE = re.compile(r"^<!--\s*page\s+(\d+)\s+of\s+(\d+)\s*-->\s*$", re.I)
OPTION_RE = re.compile(r"(?:^|(?<=[\s.!?;:·•]))([A-O])\)\s*")
QUESTION_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?\*{0,2}(\d{1,2})\s*[.．、]\s*\*{0,2}\s*(.*)$"
)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
ROMAN = {"Ⅰ": "I", "Ⅱ": "II", "Ⅲ": "III", "Ⅳ": "IV", "Ⅴ": "V"}


def clean_line(line: str) -> str:
    line = line.replace("\u00a0", " ").replace("\u3000", " ")
    line = line.replace("（", "(").replace("）", ")")
    line = re.sub(r"[ \t]+", " ", line)
    return line.strip()


def normalize_markdown(text: str, meta: dict | None = None) -> str:
    """Drop page markers, running footers and OCR chatter.

    ``meta`` may carry ``title``/``year``/``level`` used by footer patterns.
    """
    meta = meta or {}
    title = (meta.get("title") or "").strip()
    stem_words = [w for w in (title, "四级", "六级") if w]
    # A few substitutions repeat across scan-only answer books.
    for wrong, right in (
        ("答沂案", "答案"),
        ("答素", "答案"),
        ("笞案", "答案"),
        ("解→", "解析"),
        ("男十", "男士"),
        ("女十", "女士"),
    ):
        text = text.replace(wrong, right)
    # Escaped blanks (``\_26\_``) are noise once the cloze parser rebuilds them.
    text = text.replace("\\_", "")
    text = re.sub(r"\s*淘宝\s*[:：]?\s*谈辰图书企业店\s*", " ", text)
    text = re.sub(r"(?m)^\s*(?:淘宝|谈辰图书企业店)\s*$", "", text)
    text = re.sub(r"\s*(?:淘宝|谈辰)\s*", " ", text)
    text = re.sub(r"</?u>", "", text)
    text = re.sub(r"(\d)(words?)\b", r"\1 \2", text)
    out = []
    page_no = 0
    for raw in text.splitlines():
        line = clean_line(raw)
        match = PAGE_RE.match(line)
        if match:
            page_no = int(match.group(1))
            continue
        if not line:
            if out and out[-1] != "":
                out.append("")
            continue
        if line in {"口", "音频", "|", "｜"}:
            continue
        if re.search(r"QR\s*code|二维码", line, re.I) and len(line) < 120:
            continue
        if _is_footer(line, stem_words, page_no):
            continue
        out.append(line)
    # Collapse runs of blank lines.
    cleaned = []
    for line in out:
        if line == "" and (not cleaned or cleaned[-1] == ""):
            continue
        cleaned.append(line)
    text = "\n".join(cleaned).strip()
    text = re.sub(r"(?m)^(\s*#*\s*Part)\s*N\b", r"\1 IV", text)
    if not re.search(r"Part\s*[IVXⅠⅡⅢⅣ1-4]+\s*[^\n]{0,40}Listening", text, re.I):
        text = re.sub(
            r"(?m)^(\s*Directions:\s*In this section, you will hear)",
            r"Part II Listening Comprehension\n\n\1",
            text,
            count=1,
        )
    return text


def _is_footer(line: str, words, page_no: int) -> bool:
    plain = re.sub(r"[·•.\s]", "", line)
    if plain.isdigit() and len(plain) <= 3:
        return True
    if re.fullmatch(r"第?\s*\d{1,3}\s*页", line):
        return True
    if re.search(r"\d{4}\s*年\s*\d{1,2}\s*月", line) and any(
        word in line for word in words
    ):
        return True
    if re.fullmatch(r"[·•]?\s*\d{4}\s*年.*(四级|六级).*[·•]?", line):
        return True
    if re.fullmatch(r"(四级|六级)\s*\d{4}\.\d{1,2}\s*第[一二三四五六]套", line):
        return True
    if re.fullmatch(r"\d{4}\.\d{1,2}\s*(四级|六级).*", line) and len(line) < 60:
        return True
    return False


def split_options(text: str, letters: str = "ABCDEFGHIJKLMNO"):
    """Return (stem, ordered options) from one question block.

    OCR frequently puts A/C on one line and B/D on the next, so the result is
    sorted by letter rather than by reading order.
    """
    allowed = set(letters)
    matches = [
        match
        for match in OPTION_RE.finditer(text)
        if match.group(1) in allowed
    ]
    if not matches:
        return text.strip(), []
    stem = text[: matches[0].start()].strip()
    options = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        value = text[match.end() : end].strip()
        value = re.split(
            r"\s+(?:are|is)\s+based\s+on\s+the\s+following\s+passage",
            value,
            maxsplit=1,
            flags=re.I,
        )[0]
        value = value.split("##", 1)[0]
        value = re.sub(r"\s+", " ", value).strip(" |·•")
        if value:
            options.append({"key": match.group(1), "text": value})
    dedup = {}
    for option in options:
        dedup.setdefault(option["key"], option)
    return stem, [dedup[key] for key in sorted(dedup)]


def question_blocks(lines, low: int, high: int):
    """Group lines into {number: text} inside an inclusive number range."""
    numbers = "|".join(str(number) for number in range(low, high + 1))
    lines = [
        part
        for line in lines
        for part in re.split(
            rf"\s+(?=(?:{numbers})\.\s+[A-Z])", line
        )
    ]
    blocks = []
    current = None
    for line in lines:
        match = QUESTION_RE.match(line)
        if match and low <= int(match.group(1)) <= high:
            if current:
                blocks.append(current)
            current = [int(match.group(1)), line]
            continue
        if current is not None:
            current[1] += "\n" + line
    if current:
        blocks.append(current)
    result = {}
    for number, text in blocks:
        if number in result:
            result[number] += "\n" + text
        else:
            result[number] = text
    return result


def english_stem(text: str) -> str:
    """Keep the English question sentence from a bilingual answer block."""
    text = re.sub(r"\s+", " ", text).strip()
    match = CJK_RE.search(text)
    if match and match.start() > 0:
        return text[: match.start()].strip()
    return text


def find_answer(text: str, allowed="ABCDEFGHIJKLMNO"):
    """Extract the single correct letter from an explanation block.

    Returns ``(letter, ambiguous)``. Explanations usually name distractors
    before the conclusion, so the last strong statement wins.
    """
    allowed_set = set(allowed)
    strong = []
    patterns = (
        r"(?m)^\s*([A-Z])\s*[。．.]\s*(?:根据题干|根据|定位|由题干)",
        r"(?m)^\s*([A-Z])\)\s*【(?:语法判断|精析|定位|考点)",
        r"故\s*([A-Z])\)[^。；\n]{0,80}?为答案",
        r"故答案选\s*([A-Z])",
        r"([A-Z])\s*为正确答案",
        r"(?:所以)?此题选\s*([A-Z])",
        r"([A-Z])\s*选项[^。；\n]{0,120}?故为答案",
        r"([A-Z])\s*项[^。；\n]{0,100}?故为答案",
        r"正确答案(?:是|为|[:：])?\s*([A-Z])",
        r"答案解析\s*[:：]?\s*([A-Z])",
        r"解析\s*答案\s*(?:是|为|[:：])?\s*\$?\s*([A-Z])\b",
        r"答案(?:是|为|[:：])\s*[析解]?\s*([A-Z])\s*项?",
        r"故答案(?:是|为)?\s*([A-O])",
        r"选项\s*([A-O])\s*(?:是|为)?\s*正确答案",
        r"选项\s*([A-O])[^。；\n]{0,40}?(?:正确|正确答案)",
        r"选项\s*([A-O])[^。；\n]{0,100}?故为正确答案",
        r"选项\s*[析解]?\s*([A-Z])[^。；\n]{0,120}?故为正确(?:选项|答案)",
        r"([A-Z])\s*选项[^。；\n]{0,120}?(?:正确|相符|符合|一致)",
        r"([A-O])\s*项[^。；\n]{0,24}?(?:相符|一致|符合|正确|正确答案)",
        r"([A-O])\s*项[^。；\n]{0,100}?故为正确答案",
        r"([A-O])\s*项[^。；\n]{0,140}?故[^。；\n]{0,12}正确答案",
        r"故\s*([A-O])\s*(?:为|是)?\s*正确(?:选项|答案)",
        r"故(?:选|选项)\s*([A-O])(?=\s*(?:正确|项|。|，|,|$))",
        r"故[^。；\n]{0,8}选\s*([A-Z])",
        r"本题选\s*([A-Z])",
        r"应(?:选|选择)\s*([A-O])",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            letter = match.group(1)
            if letter in allowed_set:
                strong.append(letter)
    if strong:
        unique = list(dict.fromkeys(strong))
        return strong[-1], len(unique) > 1
    weak = [
        match.group(1)
        for match in re.finditer(r"选项\s*([A-O])", text)
        if match.group(1) in allowed_set
    ]
    if weak:
        unique = list(dict.fromkeys(weak))
        return weak[-1], len(unique) > 1
    return "", True


def instructions_after(text: str) -> str:
    """Text after ``Directions:`` up to the first question/passage marker."""
    match = re.search(r"Directions?\s*[:：]", text, re.I)
    if not match:
        return ""
    body = text[match.end() :].strip()
    return body


def first_paragraph(text: str) -> str:
    return re.split(r"\n\s*\n", text.strip(), maxsplit=1)[0]


def tidy(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
