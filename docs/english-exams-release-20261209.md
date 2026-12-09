# 英语四六级题库上线手册（2026-12-09）

## 0. 一页摘要

| 项目 | 内容 |
| --- | --- |
| 变更类型 | **纯数据更新 + Storage 音频上传** |
| 是否需要建表/迁移 | **不需要**（生产英语五张表已存在） |
| 是否需要发版前后端 | **不需要** |
| 目标 | 英语题库由 3 套扩展为 30 套：269 个答题组、1705 道题 |
| 新增/更新 | 新增 27 套，同 ID 更新 3 套 |
| 预计耗时 | 10–30 分钟，主要取决于 387 MB 音频上传带宽 |
| 停机 | 不需要；导入是幂等 upsert |
| 回滚 | 重新导入旧清单 + 将新增 27 套置为 archived |
| 操作对象 | 生产 Supabase 项目 + 私有 Storage bucket |

**本次没有“新表”。** 所谓上线，是把清单中的试卷、答题组、题目、答案写入现有 `exam_*` 表，并把 30 个 MP3 上传到现有 Storage。只有五张英语表不存在时，才需要按第 7 节执行迁移。

## 1. 交付物

### 1.1 开发交给运维

| 文件 | 大小 | SHA-256 |
| --- | --- | --- |
| `audio.zip` | 388 MB | `9d3b0623bce111d80482cb7f23e30461ad6ed2d2296102fad61c270499be49a3` |
| `english-exams-manifest.json` | 3.4 MB | `e1cc8b5b972cf4caec3fb3a1c957d51a0fb9daed3c3af3b4cd376e03031d61f4` |

- 音频**不在 Git 中**，必须单独传。
- 清单在 Git 的 `data/english-exams-manifest.json` 也有；如果运维直接 checkout tag，可不再单独发清单，但仍建议核对哈希。
- 生产 `.env`、service role key、数据库备份**不要**和上述文件放在同一个包。

### 1.2 开发在 Git 中提供

- 代码/工具：`scripts/english/*`、`scripts/apply_english_postprocess.py`
- 数据源：`data/english-exams-manifest.json`、`asr-transcripts.json`、`postprocess.json`、`audio-timings.json`、`overrides/`、`reports/`
- 文档与测试：`docs/english-exams.md`、本文、`tests/test_english_*`

开发完成合并后创建固定 tag，例如 `english-2026-12-09`。运维只认 tag 或 commit SHA，不跟会移动的分支 HEAD。

## 2. 上线前检查

### 2.1 生产现状

在 Supabase SQL Editor 执行：

```sql
select count(*) from exam_papers;       -- 预期 3
select count(*) from exam_sections;     -- 预期 27
select count(*) from exam_questions;    -- 预期 171
```

不是 3/27/171 时先停下来，确认线上是否已导入过部分新数据，不要盲目继续。

### 2.2 表与 Storage

```sql
select to_regclass('public.exam_papers') as papers,
       to_regclass('public.exam_sections') as sections,
       to_regclass('public.exam_questions') as questions,
       to_regclass('public.exam_question_answers') as answers,
       to_regclass('public.exam_attempts') as attempts;
```

五项都不应为空。再确认 Storage bucket（默认 `mathonline`）至少有 **450 MB** 余量。

### 2.3 备份

首选 Supabase 控制台的数据库备份/PITR。需要临时快照时可执行：

```sql
create table public.exam_papers_bak_20261209 as table public.exam_papers;
create table public.exam_sections_bak_20261209 as table public.exam_sections;
create table public.exam_questions_bak_20261209 as table public.exam_questions;
create table public.exam_question_answers_bak_20261209 as table public.exam_question_answers;
```

`exam_attempts` 是用户作答，**不要覆盖或删除**。

## 3. 运维执行步骤

### 3.1 切到固定版本

```bash
git fetch --tags
git checkout english-2026-12-09
git status --short          # 必须为空
git rev-parse HEAD          # 记录到变更单
```

如果还没有 tag，使用开发提供的完整 commit SHA。

### 3.2 校验交付物

```bash
sha256sum data/english-exams-manifest.json
# e1cc8b5b972cf4caec3fb3a1c957d51a0fb9daed3c3af3b4cd376e03031d61f4

sha256sum /path/to/audio.zip
# 9d3b0623bce111d80482cb7f23e30461ad6ed2d2296102fad61c270499be49a3

unzip /path/to/audio.zip -d /data/english-audio
ls /data/english-audio/*.mp3 | wc -l    # 30
```

`--audio-dir` 必须指向解压后的目录，不能指向 zip。

### 3.3 配置生产环境

```bash
export APP_MODE=supabase
export SUPABASE_URL='https://<project>.supabase.co'
export SUPABASE_SERVICE_ROLE_KEY='<service-role-key>'
export SUPABASE_ANON_KEY='<anon-key>'
export SUPABASE_BUCKET='mathonline'
```

或使用权限受限的 env 文件：

```bash
set -a
. /secure/english-prod.env
set +a
```

不要把这些值写进仓库、聊天记录或命令行历史。

### 3.4 预演

```bash
cd /path/to/mathonline
python -X utf8 scripts/import_english_exams.py \
  data/english-exams-manifest.json \
  --audio-dir /data/english-audio \
  --dry-run
```

线上现有 3 套时，预期：

```json
{
  "dry_run": true,
  "papers": 30,
  "new_papers": 27,
  "sections": 269,
  "questions": 1705
}
```

预演会校验清单结构、音频文件大小和 SHA-256；任何一项不符都停止。

### 3.5 正式导入

```bash
time python -X utf8 scripts/import_english_exams.py \
  data/english-exams-manifest.json \
  --audio-dir /data/english-audio
```

参考计数：

| 计数 | 预期 |
| --- | --- |
| `papers_created` | 27 |
| `papers_updated` | 0–3 |
| `sections_created` | 242 |
| `sections_updated` | 0–27 |
| `questions_created` | 1534 |
| `questions_updated` | 0–171 |
| `assets_added` | 27 |
| `audio_reused` | 3 |

最终库内必须是：

```text
exam_papers = 30
exam_sections = 269
exam_questions = 1705
exam_question_answers = 1705
media_assets(purpose = 'exam_audio') = 30
```

导入中断可直接重跑，脚本按稳定 ID upsert，不会重复建卷。

## 4. 上线验收

### 4.1 API 总数

```bash
curl -s https://www.mathonline.top/api/v1/english/catalog \
  | jq '{total_papers,total_sections,total_questions,years}'
```

预期 `30 / 269 / 1705`；`years` 包含 2024-06、2024-12、2025-06、2025-12、2026-06。

### 4.2 新批次

```bash
curl -s 'https://www.mathonline.top/api/v1/english/sections?year=2024-12&page=1' \
  | jq '{total, papers: [.items[].paper_id] | unique}'
```

应包含 `cet4-2024-12-p1/p2/p3`、`cet6-2024-12-p1/p2/p3`。

### 4.3 删除的阅读组不可访问

```bash
curl -s -o /dev/null -w '%{http_code}\n' \
  https://www.mathonline.top/api/v1/english/sections/cet4-2024-12-p2-reading-2
# 必须为 404
```

### 4.4 关键数据

```sql
-- 30 套的每个听力组都应有原文
select count(*) from exam_sections
where kind like 'listening_%'
  and coalesce(length(transcript), 0) = 0;
-- 预期 0

-- 不应再有文章为空的仔细阅读组
select count(*) from exam_sections
where kind = 'careful_reading' and length(passage_text) < 200;
-- 预期 0

-- 2024-12 四级第二套：8 组 / 52 题
select count(*) as sections, sum(question_count) as questions
from exam_sections
where paper_id = 'cet4-2024-12-p2';
-- 预期 8 / 52

-- ASR 原文说明
select id, left(transcript, 30)
from exam_sections
where paper_id = 'cet6-2026-06-p1'
  and kind like 'listening_%';
-- 以“未找到原文。以下是 TTS 模型识别的结果”开头
```

### 4.5 音频

```bash
curl -s -D - -o /dev/null \
  -H 'Range: bytes=0-1023' \
  https://www.mathonline.top/api/v1/english/audio/cet4-2024-06-p1
# 预期 206 Partial Content、content-type: audio/mpeg
```

### 4.6 前端

- `/english` 年份筛选出现 5 个考次。
- 打开新卷为 9 组 / 57 题；打开 `cet4-2024-12-p2` 为 8 组 / 52 题。
- 登录提交一组听力，能看到答案、解析和听力原文；ASR 原文带“未找到原文”提示。

## 5. 回滚

导入只新增/更新，不删除。回滚分两步：

### 5.1 恢复原有 3 套内容

从 Git 提交 `a8dc507` 取旧清单，重新导入：

```bash
python -X utf8 scripts/import_english_exams.py \
  /path/to/old-3-paper-manifest.json \
  --audio-dir /data/english-audio
```

### 5.2 隐藏新增批次

```sql
-- 确认范围：正好 27 套
select id from exam_papers
where id in ('cet4-2025-12-p2', 'cet4-2025-12-p3', 'cet6-2025-12-p3')
   or exam_date in ('2024-06', '2024-12', '2025-06', '2026-06');

-- 归档，不删除用户作答
update exam_papers
set status = 'archived'
where id in ('cet4-2025-12-p2', 'cet4-2025-12-p3', 'cet6-2025-12-p3')
   or exam_date in ('2024-06', '2024-12', '2025-06', '2026-06');
```

`catalog` 只统计 `status='published'`，归档后立即从前端隐藏。音频对象可以保留。

> 注意：不要先导入包含 `cet4-2024-12-p2-reading-2` 的旧 9 组版本。导入器不删除多余组；当前生产从未导入该版本，正常不会遇到。

## 6. 已知内容口径

- 2024-12 四级第二套为 8 组 / 52 题：源 PDF 的仔细阅读第二篇正文截断，按“无法作答就不显示”删除 Q51–55。
- 4 道听力题只有选项、没有题干（2024-06 四级第二/三套 Q11、2024-06 六级第一套 Q8、2025-06 六级第一套 Q3）；题干在音频中，属正常形式。
- 9 套听力原文为 ASR 转写，文首标注“未找到原文。以下是 TTS 模型识别的结果”，可能有识别错误，不是官方原文。
- 部分第三套听力按官方说明复用第二套音频。

## 7. 表不存在时的一次性迁移

仅当第 2.2 节检查发现五张表为空时执行，顺序不可颠倒：

```bash
psql "$DATABASE_URL" -f supabase/release/20261205_english_exams_preflight.sql
psql "$DATABASE_URL" -f supabase/release/20261205_english_exams_upgrade.sql
psql "$DATABASE_URL" -f supabase/release/20261205_english_exams_postcheck.sql
```

当前生产已有 3 套英语题，正常情况下跳过本节。

## 8. 故障处理

| 现象 | 处理 |
| --- | --- |
| 音频 SHA/大小不符 | 重新解压/重新传输，不要跳过校验 |
| `new_papers` 不是 27 | 线上可能已导入部分批次，先查 `exam_papers` |
| Storage 403 | 检查 service role key、bucket 名和 bucket 是否存在 |
| 导入超时 | 直接重跑；幂等 upsert |
| catalog 仍为 3 套 | 检查 `APP_MODE`、项目 URL、试卷 `status` |
| 某个阅读组仍存在 | 确认没有导入旧 9 组清单；必要时手工清理该组 |
| 音频 401/404 | 确认试卷已 published；音频为私有，通过签名接口访问 |

## 9. Git 与运维交付边界

### 可直接提交并合并主分支

```text
data/english-exams-manifest.json
data/english/asr-transcripts.json
data/english/postprocess.json
data/english/audio-timings.json
data/english/overrides/*.json
data/english/reports/*.json
scripts/english/*.py
scripts/apply_english_postprocess.py
tests/test_english_parse.py
tests/test_english_postprocess.py
docs/english-exams.md
docs/english-exams-release-20261209.md
.gitignore
```

### 必须单独交给运维

```text
audio.zip（或解压后的 30 个 MP3）
english-exams-manifest.json（若运维不 checkout Git tag）
生产 Supabase 凭据（走密钥管理）
数据库备份/PITR（运维侧保存）
```

### 不要提交

```text
data/english/audio/*.mp3
data/english/audio.zip
output/english-release-20261208/
tmp/
output/english-ocr/
*.sqlite
.env
```

## 10. 变更记录

| 日期 | 内容 |
| --- | --- |
| 2026-12-09 | 30 套 / 269 组 / 1705 题；新增 2024-06、2024-12；ASR 补 9 套听力原文；删除 2024-12 四级第二套文章缺失的阅读组 |
