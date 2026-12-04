"""英语四六级真题清单的校验模型。

导入器只信任通过这里校验的清单：题号、选项、答案和听力时间段必须自洽，
否则宁可中止导入，也不把半套题写进题库。
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, model_validator

ID_PATTERN = r"^[a-zA-Z0-9][\w.-]{0,159}$"
SECTION_KINDS = (
    "writing",
    "listening_news",
    "listening_conversation",
    "listening_passage",
    "banked_cloze",
    "matching",
    "careful_reading",
    "translation",
)
BANK_KINDS = ("banked_cloze", "matching")
TEXT_KINDS = ("writing", "translation")


class ExamOption(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(pattern=r"^[A-Z]$")
    text: str = Field(min_length=1, max_length=2000)


class ExamQuestionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=ID_PATTERN)
    number: int = Field(ge=1, le=999)
    stem: str = Field(default="", max_length=10000)
    options: list[ExamOption] = Field(default_factory=list, max_length=26)
    answer_kind: str = Field(default="choice", pattern=r"^(choice|text)$")
    score: float = Field(default=1, ge=0, le=20)
    order_index: int = Field(ge=1, le=999)
    correct_options: list[str] = Field(default_factory=list, max_length=26)
    answer_text: str = Field(default="", max_length=20000)
    explanation: str = Field(default="", max_length=10000)

    @model_validator(mode="after")
    def consistency(self):
        keys = [option.key for option in self.options]
        if len(keys) != len(set(keys)):
            raise ValueError(f"第 {self.number} 题选项重复")
        if self.answer_kind == "text":
            if self.correct_options:
                raise ValueError(f"第 {self.number} 题是文字作答，不应有选项答案")
        else:
            if not self.correct_options:
                raise ValueError(f"第 {self.number} 题缺少正确答案")
            if not set(self.correct_options) <= set(keys) and self.options:
                raise ValueError(f"第 {self.number} 题答案不在选项中")
        return self


class ExamSectionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=ID_PATTERN)
    kind: str = Field(pattern=r"^(" + "|".join(SECTION_KINDS) + r")$")
    title: str = Field(min_length=1, max_length=200)
    subtitle: str = Field(default="", max_length=200)
    instructions: str = Field(default="", max_length=10000)
    passage_title: str = Field(default="", max_length=500)
    passage_text: str = Field(default="", max_length=60000)
    bank: list[ExamOption] = Field(default_factory=list, max_length=26)
    transcript: str = Field(default="", max_length=60000)
    audio_start_ms: int | None = Field(default=None, ge=0)
    audio_end_ms: int | None = Field(default=None, ge=0)
    order_index: int = Field(ge=1, le=99)
    questions: list[ExamQuestionRecord] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def consistency(self):
        numbers = [q.number for q in self.questions]
        if len(numbers) != len(set(numbers)):
            raise ValueError(f"{self.id} 的题号重复")
        orders = [q.order_index for q in self.questions]
        if len(orders) != len(set(orders)):
            raise ValueError(f"{self.id} 的顺序号重复")
        ids = [q.id for q in self.questions]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{self.id} 的题目 ID 重复")
        if self.kind in BANK_KINDS:
            keys = [option.key for option in self.bank]
            if len(keys) != len(set(keys)) or not keys:
                raise ValueError(f"{self.id} 的词库/段落字母无效")
            for question in self.questions:
                if question.answer_kind != "choice":
                    raise ValueError(f"{self.id} 的匹配题必须是选择题")
                if not set(question.correct_options) <= set(keys):
                    raise ValueError(f"{self.id} 第 {question.number} 题答案不在词库中")
                if question.options:
                    raise ValueError(f"{self.id} 的匹配题不应重复选项")
        if self.kind in TEXT_KINDS:
            if len(self.questions) != 1 or self.questions[0].answer_kind != "text":
                raise ValueError(f"{self.id} 应是单道文字题")
            if not self.questions[0].answer_text.strip():
                raise ValueError(f"{self.id} 缺少参考范文/译文")
        if self.kind.startswith("listening_"):
            if not self.instructions.strip():
                raise ValueError(f"{self.id} 缺少听力指令")
            if (self.audio_start_ms is None) != (self.audio_end_ms is None):
                raise ValueError(f"{self.id} 的听力时间段不完整")
            if (
                self.audio_start_ms is not None
                and self.audio_end_ms is not None
                and self.audio_start_ms >= self.audio_end_ms
            ):
                raise ValueError(f"{self.id} 的听力时间段无效")
        if self.kind == "careful_reading":
            for question in self.questions:
                if len(question.options) != 4:
                    raise ValueError(f"{self.id} 第 {question.number} 题应有四个选项")
        return self


class ExamAudioRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: str = Field(pattern=ID_PATTERN)
    file: str = Field(min_length=1, max_length=300)
    content_type: str = Field(default="audio/mpeg", max_length=100)
    size: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    duration_ms: int = Field(gt=0)


class ExamPaperRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=ID_PATTERN)
    level: str = Field(pattern=r"^(cet4|cet6)$")
    exam_date: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    paper_no: int = Field(ge=1, le=9)
    title: str = Field(min_length=1, max_length=200)
    source_note: str = Field(default="", max_length=1000)
    status: str = Field(default="published", pattern=r"^(draft|published)$")
    audio: ExamAudioRecord | None = None
    sections: list[ExamSectionRecord] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def consistency(self):
        orders = [section.order_index for section in self.sections]
        if len(orders) != len(set(orders)):
            raise ValueError(f"{self.id} 的答题组顺序重复")
        ids = [section.id for section in self.sections]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{self.id} 的答题组 ID 重复")
        if self.status == "published":
            for section in self.sections:
                if not section.questions:
                    raise ValueError(f"{self.id} 存在空答题组")
                if section.kind.startswith("listening_") and not self.audio:
                    raise ValueError(f"{self.id} 的听力题缺少音频")
        return self


class ExamManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: int = Field(ge=1, le=1)
    kind: str = Field(pattern=r"^english-exams$")
    generated_at: str = Field(max_length=64)
    papers: list[ExamPaperRecord] = Field(min_length=1)

    @model_validator(mode="after")
    def consistency(self):
        paper_ids = [paper.id for paper in self.papers]
        if len(paper_ids) != len(set(paper_ids)):
            raise ValueError("试卷 ID 重复")
        seen_keys = set()
        question_ids = []
        for paper in self.papers:
            key = (paper.level, paper.exam_date, paper.paper_no)
            if key in seen_keys:
                raise ValueError("同级别、同考试、同套卷重复")
            seen_keys.add(key)
            for section in paper.sections:
                question_ids.extend(q.id for q in section.questions)
        if len(question_ids) != len(set(question_ids)):
            raise ValueError("题目 ID 重复")
        return self


def manifest_summary(manifest):
    papers = manifest.papers
    sections = sum(len(paper.sections) for paper in papers)
    questions = sum(
        len(section.questions) for paper in papers for section in paper.sections
    )
    return {
        "papers": len(papers),
        "sections": sections,
        "questions": questions,
        "levels": sorted({paper.level for paper in papers}),
        "dates": sorted({paper.exam_date for paper in papers}),
    }


def slug(value: str) -> str:
    """Stable ASCII id fragment for a source filename/date."""
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
