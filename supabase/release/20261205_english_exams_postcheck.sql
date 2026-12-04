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
