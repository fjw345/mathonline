"""英语四六级上线包：生成结果不漂移，检查脚本覆盖关键对象。"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "supabase" / "release"
UPGRADE = RELEASE / "20261205_english_exams_upgrade.sql"
PREFLIGHT = RELEASE / "20261205_english_exams_preflight.sql"
POSTCHECK = RELEASE / "20261205_english_exams_postcheck.sql"
DOC = ROOT / "docs" / "english-exams.md"

TABLES = (
    "exam_papers",
    "exam_sections",
    "exam_questions",
    "exam_question_answers",
    "exam_attempts",
)


def read(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def generator():
    spec = importlib.util.spec_from_file_location(
        "build_english_release_sql",
        ROOT / "scripts" / "build_english_release_sql.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_upgrade_matches_generator():
    assert generator().build_upgrade() == read(UPGRADE)
    assert generator().PREFLIGHT_SQL == read(PREFLIGHT)
    assert generator().POSTCHECK_SQL == read(POSTCHECK)


def test_upgrade_is_one_transaction_with_guard():
    text = read(UPGRADE)
    lines = [line.strip() for line in text.splitlines()]
    assert lines.count("begin;") == 1
    assert lines.count("commit;") == 1
    assert lines.index("begin;") < lines.index("commit;")
    assert lines.count("notify pgrst, 'reload schema';") == 1
    assert "检测到英语四六级题库对象已存在" in text
    assert text.index("do $$") < text.index("create table public.exam_papers")
    for table in TABLES:
        assert text.count("create table public." + table) == 1
    assert "exam_audio" in text
    assert "enable row level security" in text
    assert text.count("$$") % 2 == 0


def test_checks_cover_tables_rls_and_audio():
    pre, post = read(PREFLIGHT), read(POSTCHECK)
    for table in TABLES:
        assert table in pre
        assert table in post
    assert "本发布状态" in pre
    assert "总体结果" in post
    assert "PASS" in post and "FAIL" in post
    assert "relrowsecurity" in post
    assert "service_role" in post
    assert "exam_audio" in post


def test_docs_name_release_files_and_import():
    doc = read(DOC)
    for name in (
        "20261205_english_exams_preflight.sql",
        "20261205_english_exams_upgrade.sql",
        "20261205_english_exams_postcheck.sql",
    ):
        assert name in doc
    assert "scripts/import_english_exams.py" in doc
    assert "scripts/english/build.py" in doc
    assert "先迁移数据库" in doc or "先迁移" in doc
    assert "exam_attempts" in doc
