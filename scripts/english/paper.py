"""把 MinerU 识别出的真题正文拆成答题组。"""

from __future__ import annotations

import re

from .text import (
    QUESTION_RE,
    clean_line,
    normalize_markdown,
    question_blocks,
    split_options,
)

PART_KEYWORDS = (
    ("writing", "writing"),
    ("listening", "listening"),
    ("reading", "reading"),
    ("translation", "translation"),
)
PART_RE = re.compile(r"^\s*#*\s*Part\s*[IVXⅠⅡⅢⅣ1-4]+", re.I)
SECTION_RE = re.compile(r"^\s*#*\s*Section\s*([A-C])\b\s*(.*)$", re.I)
PASSAGE_NUMBER = {"one": 1, "two": 2, "three": 3, "1": 1, "2": 2, "3": 3}
BLANK_RE = re.compile(r"(?:_\s*(\d{2})\s*_|\\_+\s*(\d{2})\s*\\_+|__+)\s*")


def _strip_markdown(line: str) -> str:
    line = line.strip()
    line = re.sub(r"^#{1,6}\s*", "", line)
    line = line.replace("**", "")
    return line.strip()


def split_parts(markdown: str):
    """Return [(kind, [lines])] for Writing/Listening/Reading/Translation."""
    lines = markdown.splitlines()
    parts = []
    current = None
    index = 0
    while index < len(lines):
        line = clean_line(lines[index])
        candidate = _strip_markdown(line)
        if PART_RE.match(candidate):
            probe = " ".join(
                _strip_markdown(item)
                for item in lines[index : index + 3]
                if item.strip()
            )
            kind = next(
                (code for code, word in PART_KEYWORDS if word in probe.lower()),
                None,
            )
            if kind:
                if (
                    current
                    and current["kind"] == kind
                    and sum(1 for item in current["lines"] if item.strip()) <= 2
                ):
                    current["lines"][0] = candidate
                    index += 1
                    continue
                if current:
                    parts.append(current)
                current = {"kind": kind, "lines": [candidate]}
                index += 1
                continue
        if current is not None:
            current["lines"].append(line)
        index += 1
    if current:
        parts.append(current)
    return parts


def split_sections(lines, expected=("A", "B", "C")):
    """Split a part by Section headings, filling a missing first heading."""
    spans = []
    for index, line in enumerate(lines):
        match = SECTION_RE.match(_strip_markdown(line))
        if match and match.group(1) in expected:
            spans.append((index, match.group(1), match.group(2).strip()))
    if not spans:
        return [{"letter": expected[0], "heading": "", "lines": lines}]
    if spans[0][0] > 0 and expected[0] not in {span[1] for span in spans}:
        spans.insert(0, (0, expected[0], ""))
    result = []
    for position, (start, letter, heading) in enumerate(spans):
        end = spans[position + 1][0] if position + 1 < len(spans) else len(lines)
        result.append(
            {"letter": letter, "heading": heading, "lines": lines[start:end]}
        )
    return result


def _instruction_and_body(lines):
    """Return (Directions text, passage/questions after that paragraph)."""
    text = "\n".join(lines).strip()
    match = re.search(r"Directions?\s*[:：]", text, re.I)
    if not match:
        return "", text
    after = text[match.end() :].lstrip(" :：\n")
    paragraphs = re.split(r"\n\s*\n", after, maxsplit=1)
    if len(paragraphs) == 2:
        return paragraphs[0].strip(), paragraphs[1].strip()
    # No blank line: directions usually end at a question/passage marker.
    split = re.search(
        r"(Questions?\s+\d|Passage\s+(?:One|Two|Three|\d)|[A-O]\)\s+[A-Z])",
        after,
    )
    if split and split.start() > 0:
        return after[: split.start()].strip(), after[split.start() :].strip()
    return after.strip(), ""


def _parse_question_text(text, low, high):
    blocks = question_blocks(text.splitlines(), low, high)
    questions = []
    for number in sorted(blocks):
        raw = blocks[number]
        raw_lines = raw.splitlines()
        cut = len(raw_lines)
        for index, line in enumerate(raw_lines[1:], 1):
            stripped = _strip_markdown(line)
            if re.match(r"^(Section|Part|Passage|Questions?\s+\d)\b", stripped, re.I):
                cut = index
                break
        raw = "\n".join(raw_lines[:cut])
        first_line = raw.splitlines()[0] if raw else ""
        match = QUESTION_RE.match(first_line)
        body = (match.group(2) if match else "") + "\n" + "\n".join(
            raw.splitlines()[1:]
        )
        stem, options = split_options(body)
        stem = re.sub(r"\s+", " ", stem).strip()
        # A listening paper often prints only the options; the analysis PDF
        # supplies the stem later.
        questions.append(
            {
                "number": number,
                "stem": stem,
                "options": options,
                "raw": body.strip(),
            }
        )
    missing = [n for n in range(low, high + 1) if n not in {q["number"] for q in questions}]
    return questions, missing


def _section_title(kind, letter, heading):
    heading = re.sub(r"\s+", " ", heading).strip()
    names = {
        "listening_news": "新闻报道",
        "listening_conversation": "长对话",
        "listening_passage": "听力篇章",
    }
    if kind.startswith("listening_"):
        return f"Part II Section {letter} · {names[kind]}"
    return f"Part III Section {letter} · {heading or '阅读'}"


LISTENING_KINDS = {
    "cet4": {
        "A": "listening_news",
        "B": "listening_conversation",
        "C": "listening_passage",
    },
    # CET-6 starts with long conversations, then passages, then lectures.
    "cet6": {
        "A": "listening_conversation",
        "B": "listening_passage",
        "C": "listening_passage",
    },
}


def parse_listening(part, level="cet4"):
    sections = []
    spans = split_sections(
        [_strip_markdown(line) for line in part["lines"]], ("A", "B", "C")
    )
    kinds = LISTENING_KINDS.get(level, LISTENING_KINDS["cet4"])
    for span in spans:
        letter = span["letter"]
        kind = kinds[letter]
        instructions, body = _instruction_and_body(span["lines"])
        questions, _ = _parse_question_text(body, 1, 25)
        if questions:
            subtitle = f"Questions {questions[0]['number']}–{questions[-1]['number']}"
        else:
            subtitle = f"Section {letter}"
        sections.append(
            {
                "kind": kind,
                "letter": letter,
                "title": _section_title(kind, letter, span["heading"]),
                "subtitle": subtitle,
                "instructions": instructions or "Directions: 听录音，选择最佳答案。",
                "passage_title": "",
                "passage_text": "",
                "bank": [],
                "transcript": "",
                "questions": questions,
            }
        )
    return sections


def parse_reading(part):
    sections = []
    lines = [_strip_markdown(line) for line in part["lines"]]
    spans = split_sections(lines, ("A", "B", "C"))
    by_letter = {span["letter"]: span for span in spans}

    if "A" in by_letter:
        section = _parse_cloze(by_letter["A"]["lines"])
        if section:
            sections.append(section)
    if "B" in by_letter:
        section = _parse_matching(by_letter["B"]["lines"])
        if section:
            sections.append(section)
    if "C" in by_letter:
        sections.extend(_parse_careful(by_letter["C"]["lines"]))
    return sections


def _parse_cloze(lines):
    instructions, body = _instruction_and_body(lines)
    body_lines = body.splitlines()
    bank_start = None
    for index, line in enumerate(body_lines):
        stripped = _strip_markdown(line)
        found = split_options(stripped, "ABCDEFGHIJKLMNO")[1]
        if len(found) >= 2:
            bank_start = index
            break
    if bank_start is None:
        return None
    passage = "\n".join(body_lines[:bank_start]).strip()
    bank_text = "\n".join(body_lines[bank_start:])
    # The bank is a two-column markdown table; parse cells instead of the
    # whole line so the ``| --- |`` separator is never part of a word.
    bank = []
    for line in bank_text.splitlines():
        for cell in line.split("|"):
            for match in re.finditer(
                r"([A-O])\)\s*(.*?)(?=\s+[A-O]\)|$)", cell
            ):
                text = re.sub(r"\s+", " ", match.group(2)).strip(" -|")
                if text and len(text) < 80:
                    bank.append({"key": match.group(1), "text": text})
    dedup = {}
    for option in bank:
        dedup.setdefault(option["key"], option)
    bank = [dedup[key] for key in sorted(dedup)]
    blanks = sorted(
        {
            int(match.group(1) or match.group(2))
            for match in BLANK_RE.finditer(passage)
            if match.group(1) or match.group(2)
        }
    )
    numbers = blanks or list(range(26, 36))
    # Scan-only PDFs lose the thin blank underline; the printed number is
    # still in the paragraph, so rebuild a stable placeholder for the app.
    for number in numbers:
        passage, count = re.subn(
            rf"(?<![\d.]){number}(?![\d%])", f"[[{number}]]", passage, count=1
        )
    passage = re.sub(r"(?<=[A-Za-z])(\[\[\d+\]\])", r" \1", passage)
    passage = re.sub(r"(\[\[\d+\]\])(?=[A-Za-z])", r"\1 ", passage)
    passage = re.sub(r"[ \t]{2,}", " ", passage).strip()
    questions = [
        {
            "number": number,
            "stem": "",
            "options": [],
            "raw": "",
        }
        for number in numbers
    ]
    return {
        "kind": "banked_cloze",
        "letter": "A",
        "title": "Part III Section A · 选词填空",
        "subtitle": f"Questions {numbers[0]}–{numbers[-1]}",
        "instructions": instructions,
        "passage_title": "",
        "passage_text": passage,
        "bank": bank,
        "transcript": "",
        "questions": questions,
    }


def _parse_matching(lines):
    instructions, body = _instruction_and_body(lines)
    body_lines = body.splitlines()
    first_para = None
    for index, line in enumerate(body_lines):
        if re.match(r"^[A-Z]\)\s*", _strip_markdown(line)):
            first_para = index
            break
    if first_para is None:
        return None
    title_lines = [
        _strip_markdown(line)
        for line in body_lines[:first_para]
        if _strip_markdown(line)
    ]
    title = title_lines[-1] if title_lines else ""
    last_para = first_para
    for index in range(first_para, len(body_lines)):
        line = _strip_markdown(body_lines[index])
        if QUESTION_RE.match(line) and int(QUESTION_RE.match(line).group(1)) >= 36:
            break
        if re.match(r"^[A-Z]\)\s*", line):
            last_para = index
    questions_text = "\n".join(body_lines[last_para + 1 :])
    questions, missing = _parse_question_text(questions_text, 36, 45)
    paragraphs = {}
    order = []
    current = None
    for line in body_lines[first_para : last_para + 1]:
        stripped = _strip_markdown(line)
        match = re.match(r"^([A-Z])\)\s*(.*)$", stripped)
        if match:
            current = match.group(1)
            paragraphs[current] = match.group(2).strip()
            order.append(current)
        elif current and stripped:
            # Page breaks split a paragraph; join the continuation so the
            # reading surface keeps the original paragraph structure.
            paragraphs[current] = (paragraphs[current] + " " + stripped).strip()
    passage = "\n\n".join(
        f"{key}) {paragraphs[key]}" for key in order if paragraphs.get(key)
    )
    bank = [
        {"key": key, "text": (paragraphs[key][:160] or key)}
        for key in sorted(paragraphs)
    ]
    return {
        "kind": "matching",
        "letter": "B",
        "title": "Part III Section B · 长篇阅读",
        "subtitle": "Questions 36–45",
        "instructions": instructions,
        "passage_title": title,
        "passage_text": passage,
        "bank": bank,
        "transcript": "",
        "questions": questions,
    }


def _parse_careful(lines):
    text = "\n".join(lines)
    instructions, _ = _instruction_and_body(lines)
    matches = list(
        re.finditer(
            r"^\s*#*\s*Passage\s*(One|Two|Three|1|2|3)\s*$",
            text,
            re.M | re.I,
        )
    )
    sections = []
    for position, match in enumerate(matches):
        number = PASSAGE_NUMBER[match.group(1).lower()]
        end = matches[position + 1].start() if position + 1 < len(matches) else len(text)
        block = text[match.end() : end]
        match_q = re.search(r"Questions?\s+(\d{2})\s+to\s+(\d{2})", block, re.I)
        if not match_q:
            continue
        low, high = int(match_q.group(1)), int(match_q.group(2))
        after_marker = block[match_q.end() :]
        first, _, remainder = after_marker.partition("\n")
        if re.search(r"based on the following passage", first, re.I):
            after_marker = remainder
        # Passage ends at the first numbered question.
        question_start = re.search(r"^\s*(\d{1,2})\s*[.．、]\s*", after_marker, re.M)
        if question_start:
            passage = after_marker[: question_start.start()].strip()
            questions_text = after_marker[question_start.start() :]
        else:
            passage, questions_text = after_marker.strip(), ""
        questions, missing = _parse_question_text(questions_text, low, high)
        title_line = ""
        before = block[: match_q.start()].strip()
        if before:
            title_line = before.splitlines()[-1].strip()
        sections.append(
            {
                "kind": "careful_reading",
                "letter": f"C{number}",
                "title": f"Part III Section C · 仔细阅读（Passage {number}）",
                "subtitle": f"Questions {low}–{high}",
                "instructions": instructions or "阅读短文，选择最佳答案。",
                "passage_title": title_line,
                "passage_text": passage,
                "bank": [],
                "transcript": "",
                "questions": questions,
            }
        )
    return sections


def parse_writing(part):
    instructions, body = _instruction_and_body(part["lines"])
    prompt = (body or instructions).strip()
    prompt = re.sub(r"^\s*(Directions?\s*[:：])", "", prompt, flags=re.I).strip()
    return {
        "kind": "writing",
        "letter": "",
        "title": "Part I · 写作",
        "subtitle": "Writing",
        "instructions": "按题目要求完成写作。",
        "passage_title": "",
        "passage_text": prompt,
        "bank": [],
        "transcript": "",
        "questions": [
            {
                "number": 1,
                "stem": "",
                "options": [],
                "raw": "",
                "answer_kind": "text",
            }
        ],
    }


def parse_translation(part):
    instructions, body = _instruction_and_body(part["lines"])
    prompt = (body or instructions).strip()
    prompt = re.sub(r"^\s*(Directions?\s*[:：])", "", prompt, flags=re.I).strip()
    return {
        "kind": "translation",
        "letter": "",
        "title": "Part IV · 翻译",
        "subtitle": "Translation",
        "instructions": "将下面的段落翻译成英文。",
        "passage_title": "",
        "passage_text": prompt,
        "bank": [],
        "transcript": "",
        "questions": [
            {
                "number": 1,
                "stem": "",
                "options": [],
                "raw": "",
                "answer_kind": "text",
            }
        ],
    }


def _repair_reading_tail(markdown):
    """Move reading pages printed after Part IV back before the translation."""
    match = re.search(
        r"(?m)^\s*#*\s*Part\s*(?:IV|Ⅳ|4)\b", markdown, re.I
    )
    if not match:
        return markdown
    head, tail = markdown[: match.start()], markdown[match.start() :]
    lines = tail.splitlines()
    start = None
    for index, line in enumerate(lines[1:], 1):
        stripped = _strip_markdown(line)
        numbered = re.match(r"^(\d{2})\s*[.．、]\s", stripped)
        if numbered and 46 <= int(numbered.group(1)) <= 55:
            start = index
            break
        if re.match(r"^Passage\s+(Two|Three)\b", stripped, re.I):
            start = index
            break
    if start is None:
        return markdown
    orphan = "\n".join(lines[start:]).strip()
    rest = "\n".join(lines[:start]).rstrip()
    return head.rstrip() + "\n\n" + orphan + "\n\n" + rest + "\n"


def _repair_passage_order(markdown):
    """Move questions 51-55 that were printed before the Passage Two heading."""
    match = re.search(r"(?m)^\s*#*\s*Passage\s+Two\b", markdown)
    if not match:
        return markdown
    head, tail = markdown[: match.start()], markdown[match.start() :]
    lines = head.splitlines()
    start = None
    for index in range(len(lines) - 1, -1, -1):
        if re.match(r"^\s*51\s*[.．、]\s", lines[index]):
            start = index
            break
    if start is None:
        return markdown
    end = start
    while end < len(lines) and (
        re.match(r"^\s*5[1-5]\s*[.．、]\s", lines[end]) or not lines[end].strip()
    ):
        end += 1
    block = [line for line in lines[start:end] if line.strip()]
    head = "\n".join(lines[:start] + lines[end:])
    marker = re.search(
        r"(?m)^\s*#*\s*Questions\s+51\s+to\s+55", tail, re.I
    )
    if not marker:
        return markdown
    insert = marker.end()
    return (
        head.rstrip()
        + "\n\n"
        + tail[:insert]
        + "\n\n"
        + "\n\n".join(block)
        + "\n\n"
        + tail[insert:].lstrip("\n")
    )


def parse_question_paper(text, meta=None):
    markdown = _repair_passage_order(
        _repair_reading_tail(normalize_markdown(text, meta))
    )
    meta = meta or {}
    level = meta.get("level", "cet4")
    parts = split_parts(markdown)
    sections = []
    report = {"parts": [], "missing": {}}
    for part in parts:
        report["parts"].append(part["kind"])
        if part["kind"] == "writing":
            sections.append(parse_writing(part))
        elif part["kind"] == "listening":
            sections.extend(parse_listening(part, level))
        elif part["kind"] == "reading":
            sections.extend(parse_reading(part))
        elif part["kind"] == "translation":
            sections.append(parse_translation(part))
    return sections, report
