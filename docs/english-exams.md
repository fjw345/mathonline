# 英语四六级真题

更新：2026-12-09。本文记录英语题库的拆分口径、构建脚本和上线步骤；接口和字段以代码为准。

## 1. 功能与拆分口径

菜单“英语四六级”按**答题组**训练，而不是按单题。一组对应原卷的一次连续作答：

| 原卷部分 | 组数 | 组内小题 | 共用内容 |
| --- | --- | --- | --- |
| Part I Writing | 1 | 1 道文字题 | 作文要求 |
| Part II Listening Section A/B/C | 3 | CET4：7 / 8 / 10；CET6：8 / 7 / 10 | 同一段听力音频 |
| Part III Section A 选词填空 | 1 | 26–35 | 文章 + 15 词词库 |
| Part III Section B 长篇阅读 | 1 | 36–45 | 文章 + 段落字母 |
| Part III Section C 仔细阅读 | 2 | 46–50、51–55 | 每篇各 5 题 |
| Part IV Translation | 1 | 1 道文字题 | 中文段落 |

- 听力按**大题**拆分（CET4 Section A/B/C = 新闻报道/长对话/听力篇章；CET6 = 长对话/篇章/讲座），一组连续播放，不按每篇新闻或每段对话再切。
- 听力音频仍是一套卷一个 MP3；组上保存 `audio_start_ms` / `audio_end_ms`，前端只播放本组时间段。这样避免重复转码，也能随时回到整段音频。
- 阅读按**文章**拆分：一篇长阅读带 4/5 道小题时，文章、题干和答案在同一组里。
- 选词填空和长篇阅读共用组内词库/段落字母，小题本身不重复选项。
- 写作、翻译不自动判分；提交后返回参考范文/参考译文，作为“已完成”记录。

选择题提交后返回正确答案和解析；未提交时接口不返回 `answers` 字段，也不返回听力原文。

## 2. 当前批次范围

`data/english-exams-manifest.json` 当前收录 5 个考次、30 套可导入试卷、269 个答题组、1705 道题：

| 考次 | 四级 | 六级 | 答题组 |
| --- | --- | --- | --- |
| 2026 年 6 月 | 3 套 | 3 套 | 54 |
| 2025 年 12 月 | 3 套 | 3 套 | 54 |
| 2025 年 6 月 | 3 套 | 3 套 | 54 |
| 2024 年 12 月 | 3 套 | 3 套 | 53 |
| 2024 年 6 月 | 3 套 | 3 套 | 54 |

除 2024 年 12 月四级第二套外，每套卷均为 9 个答题组、57 道题（写作 1、听力 25、选词 10、长篇 10、仔细阅读 10、翻译 1）；四级第二套删除了文章缺失的仔细阅读第二组，为 8 组、52 题。

- 每个考次的第三套按官方说明复用第二套听力音频；部分套卷的仔细阅读第二篇也与第二套共用，构建器会从第二套补全缺失的听力/阅读组，并复用对应答案。
- 2025 年 12 月四级第二套的真题 PDF 本身漏排第 49 题，题库按同一 PDF 第 7 页的文本用 `overrides` 的 `questions` 补录题干和四个选项，答案取解析给出的 C。
- 2026 年 6 月的解析 PDF 把题干和选项放在 HTML 表格中、答案写成“解析答案为X”，部分套卷省略了听力原文；缺失的原文已用硅基流动 Qwen3-ASR 按听力组转写并写入 `transcript`，文首标注“未找到原文。以下是 TTS 模型识别的结果”。
- 2024 年 12 月四级第二套的源 MP3 文件头损坏（ffmpeg 只能解出 90 秒），改用同目录考次“听力专项训练”中的同一套音频副本，并在 `overrides` 里记录 `audio_source`。
- 2024 年 6 月六级三套的真题和解析 PDF 均为扫描版，其中两套的“Part IV Translation”被 OCR 成“Part N Translation”，构建器已统一修正。
- 其余历史批次（2019–2023）源资料尚未处理；本次只交付上述 5 个考次。
- ASR 转写记录保存在 `data/english/asr-transcripts.json`；文首统一标注“未找到原文。以下是 TTS 模型识别的结果”，作为机器识别文本留存。
- 4 套各有一道听力题原卷只印选项、解析也未给题干（2024-06 四级第二/三套第 11 题、2024-06 六级第一套第 8 题、2025-06 六级第一套第 3 题）；这些题干在音频中给出，属正常听力题形式。
- 2024 年 12 月四级第二套的仔细阅读第二篇原文在源 PDF 中截断，已按“用户无法作答就不显示”的要求删除该组 5 题，不再出现在清单和前端。

## 3. 数据结构

本地 SQLite（`backend/schema.sql`）和 Supabase（`supabase/migrations/202612050001_english_exams.sql`）同构：

- `exam_papers`：级别（cet4/cet6）、考试年月、套号、标题、听力音频资产。
- `exam_sections`：答题组；`kind` 为 `writing / listening_news / listening_conversation / listening_passage / banked_cloze / matching / careful_reading / translation`；文章、词库、听力时间段、听力原文都在这里。
- `exam_questions`：组内小题，保留原卷题号；`options` 为 `[{key,text}]`，选词填空/长篇阅读的选项为空。
- `exam_question_answers`：正确答案、参考文本、解析。与题目分表，避免列表接口误带答案。
- `exam_attempts`：一人一组一行；草稿答案、提交分数、最好成绩、尝试次数和修订号。`answers` 为 `{"1":["B"]}`。

音频资产复用 `media_assets`，`purpose=exam_audio`；Supabase 迁移同时扩展了 `media_assets_purpose_check`。音频对象保持私有，`GET /api/v1/english/audio/{paper_id}` 校验试卷已发布后才签名或读取本地文件。

## 4. 构建流程（维护机）

### 3.1 环境

- WSL Ubuntu，MinerU CLI `>=4.0,<5`（本次使用 4.3.0），本地 managed parse server，`basic` 启动档。
- 维护机 ffmpeg/ffprobe 在 PATH 中。
- 可选：WSL 中安装 `faster-whisper`，只用于定位听力 Section B/C 的时间点；不参与文字识别。模型 `base.en`。

MinerU 使用 `basic` 档的原因：CET 真题正文是印刷体，ONNX 版面+OCR 对选项、段落和表格足够准确；`standard` 的 1.2B VLM 在 7 GB WSL 内存下每 9 页约 16 分钟，且会对二维码等区域产生“无法识别”的幻觉文字。扫描版解析 PDF 也用 `basic` 逐页 OCR，实测 18 页约 2 分钟。

### 3.2 生成清单

```bash
python -X utf8 scripts/english/build.py --sessions 2024-06 2024-12 2025-06 2025-12 2026-06
```

- 默认从 `E:\GitRepo\local\四六级真题\C01 大学英语四六级\大学生英语四六级` 发现试卷；可用 `ENGLISH_EXAM_ROOT` 或 `--root` 覆盖。
- `--papers cet4-2025-12-p1` 只重建指定卷；`--force` 忽略 OCR 缓存。
- OCR 结果按 PDF 内容哈希缓存在 `output/english-ocr/`；重复运行不会重复解析。
- 每套卷开始前会重启 MinerU 服务，释放 WSL 解析器占用；否则连续解析多套扫描版后 7 GB 内存会耗尽。
- 输出：
  - `data/english-exams-manifest.json`：正式导入清单，提交到 Git。
  - `data/english/reports/<paper>.json`：该卷的分组、覆盖项和警告。
  - `data/english/audio/<paper>.mp3`：80 kbps 单声道音频包，**不提交 Git**。
- 听力时间点从 Whisper 转写里找 “Section B / Section C / three passages” 等线索，可用 `data/english/audio-timings.json` 按音频 sha256 或文件名人工覆盖。

### 3.2.1 后处理（必须）

`build.py` 只生成原始清单，之后必须运行：

```bash
python -X utf8 scripts/apply_english_postprocess.py --dry-run
python -X utf8 scripts/apply_english_postprocess.py
```

- 读取 `data/english/postprocess.json`，执行三类可复现修正：删除源资料不可用的阅读组、把 ASR 转写写入 `transcript`、把第三套复用的听力原文从第二套复制过去。
- ASR 原文在 `data/english/asr-transcripts.json`；脚本统一加“未找到原文。以下是 TTS 模型识别的结果”说明，不把机器识别文本冒充官方原文。
- 脚本是幂等的：重复运行不会重复加前缀、不会重复删组；`--dry-run` 只报告变更数量，不写文件。

### 3.3 人工覆盖

OCR 偶发截断或答案句式特殊时，在 `data/english/overrides/<paper>.json` 写最小修正：

```json
{
  "answers": {"1": "A"},
  "options": {"6": {"D": "It could be rewrapped and sold by the budget supermarket."}},
  "questions": {"49": {"stem": "...", "options": {"A": "...", "B": "...", "C": "...", "D": "..."}}},
  "stems": {"16": "..."},
  "explanations": {"50": "..."},
  "passages": {"banked_cloze": "..."},
  "writing": "...",
  "translation": "...",
  "audio": {"b_ms": 394710, "c_ms": 786100}
}
```

`questions` 只用于源 PDF 漏排整题、但同页仍有官方文本的情况；构建器按题号插入到对应的仔细阅读组，不从解析中文译文倒推英文题干。`audio` 也可写到 `data/english/audio-timings.json`，按音频文件名或 sha256 覆盖 Section B/C 边界。

构建报告会列出实际覆盖项。修正后重跑 `build.py` 即可；OCR 缓存命中，通常几秒完成。

### 3.4 质量门槛

构建器在写出清单前强制检查：

- 客观题题号恰好为 1–55，听力 1–25、选词 26–35、长篇 36–45、仔细阅读 46–55。
- 每道选择题有答案；仔细阅读每题 4 个选项。
- 选词填空答案落在 15 词词库内；长篇阅读答案落在段落字母内。
- 写作/翻译有参考文本。
- 音频存在、时长在 10–30 分钟、Section 边界不越界。
- 全量清单再经 `backend.exam_models.ExamManifest` 校验 ID 和关联。

任何一套不满足就中止该套（`--keep-going` 时继续下一套），不会把半套题写进清单。

## 5. 清单格式

顶层：`schema_version=1`、`kind="english-exams"`、`generated_at`、`papers[]`。

每套卷包含 `id / level / exam_date / paper_no / title / source_note / status / audio / sections[]`。音频记录带 `asset_id / file / content_type / size / sha256 / duration_ms`。

每组包含 `id / kind / title / subtitle / instructions / passage_title / passage_text / bank / transcript / audio_start_ms / audio_end_ms / order_index / questions[]`。每道小题包含 `id / number / stem / options / answer_kind / score / order_index / correct_options / answer_text / explanation`。

导入器只接受这一格式；`backend/exam_models.py` 是唯一权威校验。

## 6. 上线步骤

### 6.1 先迁移数据库

按顺序执行：

1. `supabase/release/20261205_english_exams_preflight.sql`：确认五张表、音频用途约束和新列尚未存在，前置迁移正常。
2. `supabase/release/20261205_english_exams_upgrade.sql`：单事务建表、扩展 `media_assets_purpose_check`、启用 RLS 并只授权 `service_role`。
3. `supabase/release/20261205_english_exams_postcheck.sql`：确认五张表、RLS、授权、约束和索引全部为 PASS。

也可逐个执行 `supabase/migrations/202612050001_english_exams.sql`。升级包由 `python -X utf8 scripts/build_english_release_sql.py` 从迁移机械生成，改动迁移后必须重新生成并跑 `tests/test_english_release.py`。

### 6.2 再部署代码

后端新增 `/api/v1/english/*` 路由；前端新增 `/english`、`/english/:id` 页面和“英语四六级”导航。代码回滚不等于数据库回滚；新表是纯新增，旧代码不会读取。

### 6.3 导入题库与音频

本次 30 套题库的完整运维步骤、校验 SQL 和回滚方案见 [2026-12-09 上线手册](english-exams-release-20261209.md)。

音频包与清单分开交付：

1. 把 `data/english/audio/` 整个目录拷到运维执行机（当前 3 套约 45 MB；扩充后按套数增长）。
2. 确认 `.env` 指向目标 Supabase（`APP_MODE=supabase`、`SUPABASE_URL`、`SUPABASE_SERVICE_ROLE_KEY`、`SUPABASE_BUCKET`）。
3. 先预演，再正式导入：

```bash
python -X utf8 scripts/import_english_exams.py --dry-run
python -X utf8 scripts/import_english_exams.py --audio-dir /path/to/audio
```

导入是幂等的：按稳定 ID 更新，不删除清单之外的试卷、题目或用户作答。音频按内容哈希存放，同一段音频重复导入不会重写对象。`--dry-run` 只校验清单和音频文件，不写库。

本地开发：

```bash
python -X utf8 scripts/import_english_exams.py
```

音频会复制到 `data/assets/exam/audio/`，数据库默认 `data/mathonline.sqlite`；也可用 `LOCAL_DATABASE` 指向测试库。

### 6.4 存储与体积

- 音频以 80 kbps 单声道 MP3 保存，一套 23 分钟约 14 MB；发布前确认 Supabase Storage 余量。
- 音频对象不公开，前端通过后端签名地址播放，支持 Range 请求（本地 `FileResponse` 支持 `bytes` 区间）。
- 不要把 MP3 提交到 Git；`.gitignore` 已排除 `data/english/audio/`。

## 7. 验证

```powershell
$env:APP_MODE='local'
$env:LOCAL_DATABASE='tmp/agent-tests.sqlite'
$env:AI_BASE_URL=''; $env:AI_API_KEY=''; $env:AI_MODEL=''
python -X utf8 -m pytest tests/test_english_exams.py tests/test_english_parse.py tests/test_english_release.py
npm --prefix frontend run build
```

接口手工核对：

- `GET /api/v1/english/catalog` 的级别、题型、年月计数。
- `GET /api/v1/english/sections?kind=listening_news` 的组数、音频时间段和进度。
- 未登录 `GET /api/v1/english/sections/{id}` 不含 `answers`；登录并提交后才返回答案、解析和听力原文。
- 提交同一组两次，`best_score` 保留最高分；`retry` 清空本次答案但保留最好成绩。
- `GET /api/v1/english/audio/{paper}` 返回 `audio/mpeg`，带 `Range` 时返回 206。
- 前端核对：题型筛选、听力只播本组时间段、选词填空词库、长篇阅读字母作答、仔细阅读文章、写作/翻译参考文本、移动端答题卡。

## 8. 已知限制

- OCR 仍可能有单词级截断（例如选项末词），用 overrides 修正；构建器不会自动猜测缺失文本。
- 写作/翻译不判分；当前不进入数学错题本、每日一题或考试预测。
- 听力原文来自解析 PDF，只做展示，不作为字幕逐句对齐。
- 2026-06 及更早的批次只处理有独立真题、解析和音频的套卷；第三套听力按官方说明复用第二套音频。
- 试卷、组、题的 ID 一旦导入应保持稳定；改 ID 会被视为新内容，旧记录不会自动迁移。

## 9. 回滚

- 代码回滚：直接回退部署；旧代码不读取新表，不影响数学题库。
- 数据回滚：新表只增不改，停用页面即可；如需彻底清理，先确认没有用户作答，再按依赖顺序删除 `exam_attempts → exam_question_answers → exam_questions → exam_sections → exam_papers` 和 `exam_audio` 资产。生产上不建议删除，保留数据更安全。
