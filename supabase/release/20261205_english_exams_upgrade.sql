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

begin;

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

-- 源文件：supabase/migrations/202612050001_english_exams.sql
-- 英语四六级真题：按“答题组”组织的试卷、题目、答案和用户作答。
-- 一组共用一段文章或一段听力音频，组内保留原卷题号；答案独立存放，
-- 服务端只在用户提交本组之后才返回。

create table public.exam_papers (
 id text primary key,
 level text not null check(level in ('cet4','cet6')),
 exam_date text not null check(exam_date ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
 paper_no integer not null check(paper_no between 1 and 9),
 title text not null,
 audio_asset_id text references public.media_assets(id),
 source_note text not null default '',
 status text not null default 'published' check(status in ('draft','published','archived')),
 version integer not null default 1,
 created_at timestamptz not null,
 updated_at timestamptz not null,
 unique(level, exam_date, paper_no)
);

create index exam_papers_feed on public.exam_papers(status, exam_date desc, paper_no);

create table public.exam_sections (
 id text primary key,
 paper_id text not null references public.exam_papers(id) on delete cascade,
 kind text not null check(kind in (
  'writing','listening_news','listening_conversation','listening_passage',
  'banked_cloze','matching','careful_reading','translation'
 )),
 title text not null,
 subtitle text not null default '',
 instructions text not null default '',
 passage_title text not null default '',
 passage_text text not null default '',
 bank jsonb not null default '[]',
 transcript text not null default '',
 audio_start_ms integer,
 audio_end_ms integer,
 question_count integer not null default 0,
 score numeric(6,2) not null default 0,
 order_index integer not null,
 created_at timestamptz not null,
 updated_at timestamptz not null,
 unique(paper_id, order_index)
);

create index exam_sections_kind on public.exam_sections(kind, paper_id);
create index exam_sections_paper on public.exam_sections(paper_id, order_index);

create table public.exam_questions (
 id text primary key,
 section_id text not null references public.exam_sections(id) on delete cascade,
 number integer not null check(number between 1 and 999),
 stem text not null default '',
 options jsonb not null default '[]',
 answer_kind text not null default 'choice' check(answer_kind in ('choice','text')),
 score numeric(6,2) not null default 1,
 order_index integer not null,
 created_at timestamptz not null,
 unique(section_id, number),
 unique(section_id, order_index)
);

create index exam_questions_section on public.exam_questions(section_id, order_index);

create table public.exam_question_answers (
 question_id text primary key references public.exam_questions(id) on delete cascade,
 correct_options jsonb not null default '[]',
 answer_text text not null default '',
 explanation text not null default ''
);

create table public.exam_attempts (
 id text primary key,
 user_id text not null references public.profiles(id) on delete cascade,
 section_id text not null references public.exam_sections(id) on delete cascade,
 answers jsonb not null default '{}',
 status text not null default 'draft' check(status in ('draft','submitted')),
 score numeric(6,2) not null default 0,
 max_score numeric(6,2) not null default 0,
 best_score numeric(6,2),
 attempt_no integer not null default 1,
 revision integer not null default 1,
 submitted_at timestamptz,
 created_at timestamptz not null,
 updated_at timestamptz not null,
 unique(user_id, section_id)
);

create index exam_attempts_owner on public.exam_attempts(user_id, updated_at desc);

-- Audio is served by the API after checking the paper is published, so the
-- bucket object itself stays private like question images.
alter table public.media_assets
 drop constraint if exists media_assets_purpose_check;
alter table public.media_assets
 add constraint media_assets_purpose_check
 check (purpose in ('question','answer','submission','solution','avatar','exam_audio'));

alter table public.exam_papers enable row level security;
alter table public.exam_sections enable row level security;
alter table public.exam_questions enable row level security;
alter table public.exam_question_answers enable row level security;
alter table public.exam_attempts enable row level security;

revoke all on public.exam_papers from public, anon, authenticated;
revoke all on public.exam_sections from public, anon, authenticated;
revoke all on public.exam_questions from public, anon, authenticated;
revoke all on public.exam_question_answers from public, anon, authenticated;
revoke all on public.exam_attempts from public, anon, authenticated;

grant select, insert, update, delete on public.exam_papers to service_role;
grant select, insert, update, delete on public.exam_sections to service_role;
grant select, insert, update, delete on public.exam_questions to service_role;
grant select, insert, update, delete on public.exam_question_answers to service_role;
grant select, insert, update, delete on public.exam_attempts to service_role;

notify pgrst, 'reload schema';

commit;
