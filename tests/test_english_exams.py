"""英语四六级真题：导入、分组接口、判分和音频。"""

import hashlib
import json

import pytest

from backend import english
from backend.exam_importer import import_exam_manifest


def make_manifest(audio_bytes=b"ID3fake-mp3-data"):
    digest = hashlib.sha256(audio_bytes).hexdigest()
    return {
        "schema_version": 1,
        "kind": "english-exams",
        "generated_at": "2026-12-04T00:00:00+00:00",
        "papers": [
            {
                "id": "cet4-2025-12-p1",
                "level": "cet4",
                "exam_date": "2025-12",
                "paper_no": 1,
                "title": "2025年12月大学英语四级真题（第一套）",
                "source_note": "测试",
                "status": "published",
                "audio": {
                    "asset_id": "exam-audio-cet4-2025-12-p1",
                    "file": "cet4-2025-12-p1.mp3",
                    "content_type": "audio/mpeg",
                    "size": len(audio_bytes),
                    "sha256": digest,
                    "duration_ms": 1000,
                },
                "sections": [
                    {
                        "id": "cet4-2025-12-p1-listening-a",
                        "kind": "listening_news",
                        "title": "Part II Section A · 新闻报道",
                        "subtitle": "Questions 1–2",
                        "instructions": "In this section, you will hear two news reports.",
                        "passage_title": "",
                        "passage_text": "",
                        "bank": [],
                        "transcript": "Transcript only after submit.",
                        "audio_start_ms": 0,
                        "audio_end_ms": 1000,
                        "order_index": 1,
                        "questions": [
                            {
                                "id": "cet4-2025-12-p1-listening-a-q1",
                                "number": 1,
                                "stem": "Where was the black cat found?",
                                "options": [
                                    {"key": "A", "text": "At school."},
                                    {"key": "B", "text": "Under a car."},
                                    {"key": "C", "text": "In a shop."},
                                    {"key": "D", "text": "At a charity."},
                                ],
                                "answer_kind": "choice",
                                "score": 1,
                                "order_index": 1,
                                "correct_options": ["B"],
                                "answer_text": "",
                                "explanation": "新闻开头指出在汽车引擎盖下，因此选 B。",
                            },
                            {
                                "id": "cet4-2025-12-p1-listening-a-q2",
                                "number": 2,
                                "stem": "What happened at the end?",
                                "options": [
                                    {"key": "A", "text": "It was reunited."},
                                    {"key": "B", "text": "It was injured."},
                                    {"key": "C", "text": "It was adopted."},
                                    {"key": "D", "text": "It ran away."},
                                ],
                                "answer_kind": "choice",
                                "score": 1,
                                "order_index": 2,
                                "correct_options": ["A"],
                                "answer_text": "",
                                "explanation": "结尾说它与主人团聚，因此选 A。",
                            },
                        ],
                    },
                    {
                        "id": "cet4-2025-12-p1-reading-1",
                        "kind": "careful_reading",
                        "title": "Part III Section C · 仔细阅读（Passage 1）",
                        "subtitle": "Questions 46–47",
                        "instructions": "Directions: Read and choose.",
                        "passage_title": "Daily rhythm",
                        "passage_text": "All living organisms follow a 24-hour cycle.",
                        "bank": [],
                        "transcript": "",
                        "audio_start_ms": None,
                        "audio_end_ms": None,
                        "order_index": 2,
                        "questions": [
                            {
                                "id": "cet4-2025-12-p1-reading-1-q46",
                                "number": 46,
                                "stem": "What do we learn about timing?",
                                "options": [
                                    {"key": "A", "text": "It affects health."},
                                    {"key": "B", "text": "It confines us."},
                                    {"key": "C", "text": "It follows rhythm."},
                                    {"key": "D", "text": "It holds the key."},
                                ],
                                "answer_kind": "choice",
                                "score": 1,
                                "order_index": 1,
                                "correct_options": ["A"],
                                "answer_text": "",
                                "explanation": "第一段指出会影响健康。",
                            },
                            {
                                "id": "cet4-2025-12-p1-reading-1-q47",
                                "number": 47,
                                "stem": "What about proteins?",
                                "options": [
                                    {"key": "A", "text": "They change effects."},
                                    {"key": "B", "text": "They reduce side effects."},
                                    {"key": "C", "text": "They react differently."},
                                    {"key": "D", "text": "They determine design."},
                                ],
                                "answer_kind": "choice",
                                "score": 1,
                                "order_index": 2,
                                "correct_options": ["C"],
                                "answer_text": "",
                                "explanation": "第二段指出反应会随时间变化。",
                            },
                        ],
                    },
                    {
                        "id": "cet4-2025-12-p1-writing",
                        "kind": "writing",
                        "title": "Part I · 写作",
                        "subtitle": "Writing",
                        "instructions": "Directions: 按题目要求完成写作。",
                        "passage_title": "",
                        "passage_text": "Write about enriching student life.",
                        "bank": [],
                        "transcript": "",
                        "audio_start_ms": None,
                        "audio_end_ms": None,
                        "order_index": 3,
                        "questions": [
                            {
                                "id": "cet4-2025-12-p1-writing-q1",
                                "number": 1,
                                "stem": "",
                                "options": [],
                                "answer_kind": "text",
                                "score": 0,
                                "order_index": 1,
                                "correct_options": [],
                                "answer_text": "Sample essay for students.",
                                "explanation": "",
                            }
                        ],
                    },
                ],
            }
        ],
    }


@pytest.fixture
def english_env(env, tmp_path, monkeypatch):
    import backend.exam_importer as importer

    monkeypatch.setattr(importer, "store", env["db"])
    audio_dir = tmp_path / "audio-pack"
    audio_dir.mkdir()
    payload = b"ID3fake-mp3-data"
    (audio_dir / "cet4-2025-12-p1.mp3").write_bytes(payload)
    result = import_exam_manifest(make_manifest(payload), audio_dir)
    assert result["papers_created"] == 1
    return {"env": env, "audio_dir": audio_dir, "payload": payload}


def test_manifest_import_is_idempotent(english_env):
    result = import_exam_manifest(
        make_manifest(english_env["payload"]), english_env["audio_dir"]
    )
    assert result["papers_created"] == 0
    assert result["papers_updated"] == 0
    assert result["papers_unchanged"] == 1
    assert result["sections_unchanged"] == 3
    assert result["questions_unchanged"] == 5
    paper = english_env["env"]["db"].get("exam_papers", id="cet4-2025-12-p1")
    assert paper["version"] == 1


def test_catalog_and_section_list(english_env):
    client = english_env["env"]["one"]
    catalog = client.get("/api/v1/english/catalog").json()
    assert catalog["total_papers"] == 1
    assert catalog["total_sections"] == 3
    assert catalog["total_questions"] == 5
    assert {item["code"] for item in catalog["types"]} >= {
        "listening_news",
        "careful_reading",
        "writing",
    }
    listening = client.get(
        "/api/v1/english/sections?kind=listening_news"
    ).json()
    assert listening["total"] == 1
    item = listening["items"][0]
    assert item["question_count"] == 2
    assert item["audio"]["start_ms"] == 0
    assert item["progress"] is None
    assert client.get("/api/v1/english/sections?level=cet6").json()["total"] == 0


def test_answers_are_hidden_until_submit(english_env):
    client = english_env["env"]["one"]
    sid = "cet4-2025-12-p1-listening-a"
    detail = client.get(f"/api/v1/english/sections/{sid}").json()
    assert detail["answers"] is None
    assert detail["transcript"] == ""
    assert detail["questions"][0]["stem"] == "Where was the black cat found?"
    assert "correct_options" not in detail["questions"][0]


def test_submit_grades_and_reveals_answers(english_env):
    client = english_env["env"]["one"]
    sid = "cet4-2025-12-p1-listening-a"
    draft = client.put(
        f"/api/v1/english/sections/{sid}/draft",
        json={"answers": {"1": ["B"], "2": ["B"]}},
    ).json()
    assert draft["status"] == "draft"
    assert draft["max_score"] == 2
    response = client.post(
        f"/api/v1/english/sections/{sid}/submit",
        json={"answers": {"1": ["B"], "2": ["B"]}},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["result"] == {
        "score": 1,
        "max_score": 2,
        "correct": 1,
        "objective": 2,
    }
    assert data["answers"][0]["correct"] is True
    assert data["answers"][1]["correct"] is False
    assert data["answers"][1]["correct_options"] == ["A"]
    assert data["transcript"] == "Transcript only after submit."
    assert data["progress"]["status"] == "submitted"
    # Reload keeps the submitted state and answer reveal for this user only.
    again = client.get(f"/api/v1/english/sections/{sid}").json()
    assert again["answers"][0]["selected"] == ["B"]
    other = english_env["env"]["two"].get(
        f"/api/v1/english/sections/{sid}"
    ).json()
    assert other["answers"] is None


def test_guest_cannot_submit_and_unknown_option_rejected(english_env):
    guest = english_env["env"]["guest"]
    one = english_env["env"]["one"]
    sid = "cet4-2025-12-p1-reading-1"
    assert guest.post(
        f"/api/v1/english/sections/{sid}/submit", json={"answers": {"46": ["A"]}}
    ).status_code == 401
    bad = one.post(
        f"/api/v1/english/sections/{sid}/submit", json={"answers": {"46": ["Z"]}}
    )
    assert bad.status_code == 400
    assert "不存在" in bad.json()["detail"]


def test_retry_resets_but_keeps_best_score(english_env):
    client = english_env["env"]["one"]
    sid = "cet4-2025-12-p1-reading-1"
    first = client.post(
        f"/api/v1/english/sections/{sid}/submit",
        json={"answers": {"46": ["A"], "47": ["C"]}},
    ).json()
    assert first["progress"]["best_score"] == 2
    retry = client.post(f"/api/v1/english/sections/{sid}/retry")
    assert retry.status_code == 200
    data = retry.json()
    assert data["progress"]["status"] == "draft"
    assert data["progress"]["best_score"] == 2
    assert data["answers"] is None
    again = client.post(
        f"/api/v1/english/sections/{sid}/submit",
        json={"answers": {"46": ["A"], "47": ["A"]}},
    ).json()
    assert again["progress"]["best_score"] == 2
    assert again["progress"]["score"] == 1
    history = client.get("/api/v1/english/attempts").json()
    assert history["total"] == 1
    assert history["items"][0]["progress"]["score"] == 1


def test_audio_route_supports_range(english_env):
    client = english_env["env"]["guest"]
    response = client.get("/api/v1/english/audio/cet4-2025-12-p1")
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.content == english_env["payload"]
    partial = client.get(
        "/api/v1/english/audio/cet4-2025-12-p1",
        headers={"Range": "bytes=0-3"},
    )
    assert partial.status_code == 206
    assert partial.content == english_env["payload"][:4]
    assert client.get("/api/v1/english/audio/missing").status_code == 404


def test_manifest_rejects_bad_answer():
    from backend.exam_models import ExamManifest

    data = make_manifest()
    data["papers"][0]["sections"][1]["questions"][0]["correct_options"] = ["Z"]
    with pytest.raises(Exception):
        ExamManifest.model_validate(data)


def test_normalize_answers_accepts_bank_letters():
    questions = [{"number": 26, "answer_kind": "choice", "options": []}]
    bank = [{"key": key, "text": key} for key in "ABCDEFGHIJKLMNO"]
    cleaned = english.normalize_answers({"26": ["n"]}, questions, bank)
    assert cleaned == {"26": ["N"]}
    with pytest.raises(ValueError):
        english.normalize_answers({"27": ["A"]}, questions, bank)
