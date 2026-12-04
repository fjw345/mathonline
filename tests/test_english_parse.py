"""英语试卷切分与答案提取的单元测试（不依赖 MinerU）。"""

from scripts.english.paper import parse_question_paper
from scripts.english.text import find_answer

SAMPLE = """# 大学英语四级考试2025年12月真题（第一套）

Part I Writing (30 minutes)

Directions: Write an essay about campus life. You should write at least 120 words.

Part II Listening Comprehension (25 minutes)

Section A

Directions: In this section, you will hear news reports.

Questions 1 and 2 are based on the news report you have just heard.

1. A) At school. C) In a shop. B) Under a car. D) At a charity.
2. A) It was reunited. B) It was injured. C) It was adopted. D) It ran away.

Part III Reading Comprehension (40 minutes)

Section A

Directions: Fill in each blank from the word bank.

People want to maximize their 26 of success and make a 27 from choices.

| A) approximately | B) case | C) chance | D) confused | E) crucial |

Section B

Directions: Match each statement with a paragraph.

The battle over bike lanes needs a mindset shift

A) Five years ago, the city announced bike lanes.
B) But the bike lanes were a done deal.

36. An increasing amount of data indicates bike lanes raise revenue.

Section C

Directions: Read the passages and choose the best answer.

Passage One

Questions 46 to 47 are based on the following passage.

All living organisms follow a 24-hour day-night cycle.

46. What do we learn about timing? A) It affects health. B) It confines us. C) It follows rhythm. D) It holds the key.
47. What about proteins? A) They change effects. B) They reduce side effects. C) They react differently. D) They determine design.

Part IV Translation (30 minutes)

Directions: Translate the following passage into English.

近年来，中国政府高度重视民营经济的发展。
"""


def test_question_paper_sections_and_options():
    sections, report = parse_question_paper(
        SAMPLE, {"title": "2025年12月四级真题（第一套）"}
    )
    by_kind = {section["kind"]: section for section in sections}
    assert set(by_kind) == {
        "writing",
        "listening_news",
        "banked_cloze",
        "matching",
        "careful_reading",
        "translation",
    }
    listening = by_kind["listening_news"]
    assert [q["number"] for q in listening["questions"]] == [1, 2]
    assert [option["key"] for option in listening["questions"][0]["options"]] == [
        "A",
        "B",
        "C",
        "D",
    ]
    assert listening["questions"][0]["options"][2]["text"] == "In a shop."

    cloze = by_kind["banked_cloze"]
    assert cloze["passage_text"].count("[[26]]") == 1
    assert cloze["passage_text"].count("[[27]]") == 1
    assert [option["key"] for option in cloze["bank"]] == [
        "A",
        "B",
        "C",
        "D",
        "E",
    ]

    matching = by_kind["matching"]
    assert matching["passage_title"] == "The battle over bike lanes needs a mindset shift"
    assert [option["key"] for option in matching["bank"]] == ["A", "B"]
    assert matching["questions"][0]["stem"].startswith("An increasing")

    reading = by_kind["careful_reading"]
    assert reading["passage_text"].startswith("All living organisms")
    assert "based on the following passage" not in reading["passage_text"]
    assert len(reading["questions"]) == 2

    assert by_kind["writing"]["passage_text"].startswith("Write an essay")
    assert by_kind["translation"]["passage_text"].startswith("近年来")


def test_find_answer_patterns():
    assert find_answer("因此，选项B是正确答案。")[0] == "B"
    assert find_answer("答案解析 E。由题干定位到 E 段。")[0] == "E"
    assert find_answer("故答案为N。")[0] == "N"
    assert find_answer("选项C与文章表述一致，因此为正确答案。")[0] == "C"
    assert find_answer("选项A可排除，故选项C正确。")[0] == "C"
    assert find_answer("没有给出选项。")[0] == ""
