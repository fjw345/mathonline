-- 生存模式 v1：单轮挑战主表与有序题目及逐题结算表。
begin;

create table public.survival_runs (
 id text primary key,
 user_id text not null references public.profiles(id) on delete cascade,
 mode text not null check(mode in ('ranked','custom')),
 track_id text not null default '',
 track_label text not null,
 filters jsonb not null default '{}',
 rule_version text not null default 'v1-cb',
 grading_model text not null default '',
 status text not null check(status in ('active','finished')),
 end_reason text not null default '',
 hp_half integer not null,
 max_hp_half integer not null default 20,
 current_index integer not null default 0,
 total_count integer not null,
 passed_count integer not null default 0,
 settled_count integer not null default 0,
 voided_count integer not null default 0,
 started_at timestamptz not null,
 finished_at timestamptz,
 updated_at timestamptz not null
);

create unique index survival_one_active_per_user
 on public.survival_runs(user_id)
 where status = 'active';

create index survival_leaderboard_idx
 on public.survival_runs(mode, track_id, rule_version, status, finished_at desc);

create index survival_user_history_idx
 on public.survival_runs(user_id, finished_at desc);

create table public.survival_run_items (
 id text primary key,
 run_id text not null references public.survival_runs(id) on delete cascade,
 seq integer not null,
 problem_id text not null references public.problems(id),
 problem_version integer not null,
 problem_type text not null,
 status text not null check(status in ('pending','current','settled','voided')),
 outcome text not null default '',
 hp_delta_half integer not null default 0,
 hp_after_half integer not null default 0,
 submitted_text text not null default '',
 submitted_options jsonb not null default '[]',
 grading_source text not null default '',
 grading_model text not null default '',
 score integer not null default 0,
 max_score integer not null default 1,
 grading_detail jsonb not null default '{}',
 settled_at timestamptz,
 unique(run_id, seq)
);

create index survival_items_run on public.survival_run_items(run_id, seq);

alter table public.survival_runs enable row level security;
alter table public.survival_run_items enable row level security;

revoke all on public.survival_runs from public, anon, authenticated;
revoke all on public.survival_run_items from public, anon, authenticated;

grant select, insert, update, delete on public.survival_runs to service_role;
grant select, insert, update, delete on public.survival_run_items to service_role;

notify pgrst, 'reload schema';
commit;
