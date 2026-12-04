"""生成 2026-12-05 英语四六级题库的线上发布 SQL。

迁移文件仍是权威来源；本脚本只做机械合并和固定检查脚本生成。
用法：
    python -X utf8 scripts/build_english_release_sql.py
    python -X utf8 scripts/build_english_release_sql.py --check
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "supabase" / "migrations" / "202612050001_english_exams.sql"
RELEASE = ROOT / "supabase" / "release"
UPGRADE = RELEASE / "20261205_english_exams_upgrade.sql"
PREFLIGHT = RELEASE / "20261205_english_exams_preflight.sql"
POSTCHECK = RELEASE / "20261205_english_exams_postcheck.sql"

TABLES = (
    "exam_papers",
    "exam_sections",
    "exam_questions",
    "exam_question_answers",
    "exam_attempts",
)
INDEXES = (
    "exam_papers_feed",
    "exam_sections_kind",
    "exam_sections_paper",
    "exam_questions_section",
    "exam_attempts_owner",
)

HEADER = """\
-- ============================================================================
-- 英语四六级真题题库：2026-12-05 线上数据库升级
-- 试卷 / 答题组 / 题目 / 答案 / 用户作答，五张新表与音频用途约束。
--
-- 目标：Supabase PostgreSQL（public schema）
-- 前置：初始迁移已创建 profiles、media_assets。头像迁移可以先执行；本发布会把
--       media_assets 的用途约束重建为同时包含 avatar 与 exam_audio。
--
-- 用法：
--   1. 先执行 20261205_english_exams_preflight.sql，确认「本发布状态 = 未执行」。
--   2. 在 SQL Editor 中整段粘贴执行本文件，只需执行一次。
--   3. 再执行 20261205_english_exams_postcheck.sql，确认总体结果为 PASS。
--
-- 本文件是一个事务：全部语句成功才提交，任何一步失败整段回滚。
-- 本文件由 scripts/build_english_release_sql.py 从迁移机械生成，请勿手工编辑：
--   supabase/migrations/202612050001_english_exams.sql
-- ============================================================================
"""

GUARD = """\
-- 保护：任何目标对象已存在就停止，避免把“已执行”误判为升级成功。
do $$
begin
  if to_regclass('public.exam_papers') is not null
     or to_regclass('public.exam_sections') is not null
     or to_regclass('public.exam_questions') is not null
     or to_regclass('public.exam_question_answers') is not null
     or to_regclass('public.exam_attempts') is not null
  then
    raise exception using
      message = '检测到英语四六级题库对象已存在，已停止执行。',
      hint = '本发布只执行一次；若上次只完成部分迁移，请按 preflight 的提示补齐缺失对象。';
  end if;
end
$$;
"""

PREFLIGHT_SQL = """\
-- ============================================================================
-- 2026-12-05 英语四六级题库：执行前检查（只读）
--
-- 用法：Supabase Dashboard → SQL Editor → 整段粘贴执行。
-- 判读：最后一行「本发布状态」：
--   * 未执行   → 接着执行 20261205_english_exams_upgrade.sql；
--   * 部分执行 → 不要执行升级包，按「说明」逐个补齐；
--   * 已全部执行 → 无需再执行。
-- ============================================================================

with checks(ord, item, ok, hint) as (
  values
    (1, '前置 profiles 表',
     to_regclass('public.profiles') is not null,
     '缺少时先执行初始迁移'),
    (2, '前置 media_assets 表',
     to_regclass('public.media_assets') is not null,
     '缺少时先执行初始迁移'),
    (3, '前置 service_role 角色',
     to_regrole('service_role') is not null,
     '缺失通常说明连错项目'),
    (4, '表 exam_papers 尚未创建',
     to_regclass('public.exam_papers') is null,
     '已存在说明本发布执行过；不要重复执行'),
    (5, '表 exam_sections 尚未创建',
     to_regclass('public.exam_sections') is null,
     '已存在说明本发布执行过');
)
select ord,
       item,
       case when ok then 'OK' else '缺失' end as status,
       hint as note
from checks
order by ord;

select case
         when to_regclass('public.exam_papers') is not null
              and to_regclass('public.exam_sections') is not null
              and to_regclass('public.exam_questions') is not null
              and to_regclass('public.exam_question_answers') is not null
              and to_regclass('public.exam_attempts') is not null
           then '已全部执行'
         when to_regclass('public.exam_papers') is not null
              or to_regclass('public.exam_sections') is not null
              or to_regclass('public.exam_questions') is not null
              or to_regclass('public.exam_question_answers') is not null
              or to_regclass('public.exam_attempts') is not null
           then '部分执行'
         else '未执行'
       end as "本发布状态";
"""

POSTCHECK_SQL = """\
-- ============================================================================
-- 2026-12-05 英语四六级题库：执行后校验（只读）
--
-- 判读：最后一行「总体结果」为 PASS 才能继续导入题库。
-- ============================================================================

with checks(ord, item, ok, hint) as (
  values
    (1, '表 exam_papers 存在', to_regclass('public.exam_papers') is not null, '升级脚本是否成功'),
    (2, '表 exam_sections 存在', to_regclass('public.exam_sections') is not null, '升级脚本是否成功'),
    (3, '表 exam_questions 存在', to_regclass('public.exam_questions') is not null, '升级脚本是否成功'),
    (4, '表 exam_question_answers 存在', to_regclass('public.exam_question_answers') is not null, '升级脚本是否成功'),
    (5, '表 exam_attempts 存在', to_regclass('public.exam_attempts') is not null, '升级脚本是否成功'),
    (6, 'RLS：exam_papers', (select relrowsecurity from pg_class where oid = to_regclass('public.exam_papers')), '新表必须启用 RLS'),
    (7, 'RLS：exam_sections', (select relrowsecurity from pg_class where oid = to_regclass('public.exam_sections')), '新表必须启用 RLS'),
    (8, 'RLS：exam_questions', (select relrowsecurity from pg_class where oid = to_regclass('public.exam_questions')), '新表必须启用 RLS'),
    (9, 'RLS：exam_question_answers', (select relrowsecurity from pg_class where oid = to_regclass('public.exam_question_answers')), '新表必须启用 RLS'),
    (10, 'RLS：exam_attempts', (select relrowsecurity from pg_class where oid = to_regclass('public.exam_attempts')), '新表必须启用 RLS'),
    (11, '音频用途包含 exam_audio',
     exists (select 1 from pg_constraint
             where conname = 'media_assets_purpose_check'
               and pg_get_constraintdef(oid) like '%exam_audio%'),
     '重新执行迁移中的 media_assets 约束段'),
    (12, 'service_role 可写 exam_attempts',
     exists (select 1 from information_schema.role_table_grants
             where table_schema = 'public' and table_name = 'exam_attempts'
               and grantee = 'service_role' and privilege_type = 'INSERT'),
     '重新执行迁移中的授权段')
)
select ord, item, case when ok then 'PASS' else 'FAIL' end as result, hint as note
from checks
order by ord;

select case when bool_and(ok) then 'PASS' else 'FAIL' end as "总体结果"
from (
  select to_regclass('public.exam_papers') is not null as ok
  union all select to_regclass('public.exam_sections') is not null
  union all select to_regclass('public.exam_questions') is not null
  union all select to_regclass('public.exam_question_answers') is not null
  union all select to_regclass('public.exam_attempts') is not null
  union all select (select relrowsecurity from pg_class where oid = to_regclass('public.exam_papers'))
  union all select (select relrowsecurity from pg_class where oid = to_regclass('public.exam_sections'))
  union all select (select relrowsecurity from pg_class where oid = to_regclass('public.exam_questions'))
  union all select (select relrowsecurity from pg_class where oid = to_regclass('public.exam_question_answers'))
  union all select (select relrowsecurity from pg_class where oid = to_regclass('public.exam_attempts'))
  union all select exists (
    select 1 from pg_constraint
    where conname = 'media_assets_purpose_check'
      and pg_get_constraintdef(oid) like '%exam_audio%'
  )
) as applied;
"""


def _strip_transaction(name, text):
    lines = []
    begins = commits = 0
    for line in text.splitlines():
        stripped = line.strip().lower()
        if stripped == "begin;":
            begins += 1
            continue
        if stripped == "commit;":
            commits += 1
            continue
        if stripped == "notify pgrst, 'reload schema';":
            continue
        lines.append(line)
    if begins != 1 or commits != 1:
        raise SystemExit(
            "%s: 期望恰好一个 begin; 和一个 commit;，实际 %d / %d"
            % (name, begins, commits)
        )
    return "\n".join(lines).strip("\n")


def build_upgrade():
    body = _strip_transaction(MIGRATION.name, MIGRATION.read_text(encoding="utf-8"))
    return (
        HEADER.rstrip("\n")
        + "\n\nbegin;\n\n"
        + GUARD.rstrip("\n")
        + "\n\n-- 源文件：supabase/migrations/"
        + MIGRATION.name
        + "\n"
        + body
        + "\n\nnotify pgrst, 'reload schema';\n\ncommit;\n"
    )


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description="生成英语四六级上线 SQL")
    parser.add_argument("--check", action="store_true", help="只核对，不写文件")
    args = parser.parse_args()
    outputs = {
        UPGRADE: build_upgrade(),
        PREFLIGHT: PREFLIGHT_SQL,
        POSTCHECK: POSTCHECK_SQL,
    }
    if args.check:
        for path, content in outputs.items():
            if not path.exists():
                print("缺少 %s" % path.relative_to(ROOT), file=sys.stderr)
                return 1
            current = path.read_text(encoding="utf-8").replace("\r\n", "\n")
            if current != content:
                print(
                    "发布文件与生成器不一致：%s" % path.relative_to(ROOT),
                    file=sys.stderr,
                )
                return 1
        print("发布 SQL 与生成器一致")
        return 0
    for path, content in outputs.items():
        write(path, content)
        print("已生成 %s" % path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
