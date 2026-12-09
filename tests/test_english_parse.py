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
    assert find_answer("解析答案为B)。句[3]女士建议住在豪华酒店。")[0] == "B"
    assert find_answer("A选项符合研究目的，故为正确答案。")[0] == "A"
    assert find_answer("所以答案为析C项。")[0] == "C"


TABLE_ANALYSIS = """Part II Listening Comprehension

Section A

<table><tr><td colspan=2>1. What are the speakers talking about? A) Business. C) Travel. B) Work. D) Study.</td></tr></table>

解析答案为B)。句[1]男士提到今天要谈职场晋升，故为答案。

Part III Reading Comprehension

Section C

<table><tr><td colspan=2>46. 作者对社交媒体的看法是什么？</td></tr><tr><td>A) 不现实。</td><td>C) 有问题。</td></tr><tr><td>B) 有益。</td><td>D) 难以想象。</td></tr></table>

解析答案为D)。首段末句说没有社交媒体的世界难以想象，故为答案。

Part IV Translation

Directions: Translate the passage.

参考译文：This is a reference translation for the test case only.
"""

WIDE_MATCHING = """Part III Reading Comprehension

Section B

Directions: Match each statement with a paragraph.

The future of city parks

A) Paragraph one text.
B) Paragraph two text.
C) Paragraph three text.
D) Paragraph four text.
E) Paragraph five text.
F) Paragraph six text.
G) Paragraph seven text.
H) Paragraph eight text.
I) Paragraph nine text.
J) Paragraph ten text.
K) Paragraph eleven text.
L) Paragraph twelve text.
M) Paragraph thirteen text.
N) Paragraph fourteen text.
O) Paragraph fifteen text.
P) Paragraph sixteen text.

36. A statement that belongs to paragraph P.

Section C

Passage One

Questions 46 to 50 are based on the following passage.

Body text.

46. Question one? A) One. B) Two. C) Three. D) Four.
"""


def test_analysis_html_table_answers():
    from scripts.english.answers import parse_analysis

    result = parse_analysis(TABLE_ANALYSIS, {"title": "2026年6月四级真题（第一套）"})
    assert result["answers"][1]["answer"] == "B"
    assert result["answers"][46]["answer"] == "D"


def test_matching_paragraphs_beyond_o():
    sections, _ = parse_question_paper(WIDE_MATCHING, {"title": "2026年6月四级真题"})
    matching = next(section for section in sections if section["kind"] == "matching")
    assert [option["key"] for option in matching["bank"]] == list("ABCDEFGHIJKLMNOP")
    assert matching["questions"][0]["number"] == 36
