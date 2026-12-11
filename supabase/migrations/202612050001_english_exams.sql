-- 英语四六级真题：按“答题组”组织的试卷、题目、答案和用户作答。
-- 一组共用一段文章或一段听力音频，组内保留原卷题号；答案独立存放，
-- 服务端只在用户提交本组之后才返回。
begin;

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
