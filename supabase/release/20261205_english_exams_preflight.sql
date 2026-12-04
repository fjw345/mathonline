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
