PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY);
INSERT OR IGNORE INTO schema_migrations VALUES (1);
CREATE TABLE IF NOT EXISTS profiles (id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, nickname TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user', created_at TEXT NOT NULL, avatar_asset_id TEXT);
CREATE TABLE IF NOT EXISTS local_users (id TEXT PRIMARY KEY REFERENCES profiles(id), password_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS local_sessions (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES profiles(id), expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS problem_sources (id TEXT PRIMARY KEY, name TEXT NOT NULL, year INTEGER NOT NULL, group_name TEXT NOT NULL, source_url TEXT NOT NULL DEFAULT '', rights_note TEXT NOT NULL DEFAULT '', verified INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS problems (id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES problem_sources(id), title TEXT NOT NULL, type TEXT NOT NULL, year INTEGER NOT NULL, group_name TEXT NOT NULL, subject TEXT NOT NULL, tags TEXT NOT NULL, difficulty INTEGER, status TEXT NOT NULL DEFAULT 'published', version INTEGER NOT NULL DEFAULT 1, grading_mode TEXT NOT NULL, question_images TEXT NOT NULL, question_text TEXT NOT NULL DEFAULT '', knowledge_points TEXT NOT NULL DEFAULT '[]', knowledge_source TEXT NOT NULL DEFAULT '', choice_options TEXT NOT NULL, multiple INTEGER NOT NULL DEFAULT 0, verified INTEGER NOT NULL DEFAULT 0, answer_verified INTEGER NOT NULL DEFAULT 0, manual_revision INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS problem_answers (problem_id TEXT PRIMARY KEY REFERENCES problems(id), images TEXT NOT NULL, text TEXT NOT NULL DEFAULT '', correct_options TEXT NOT NULL, provenance TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS user_problem_progress (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES profiles(id), problem_id TEXT NOT NULL REFERENCES problems(id), result TEXT NOT NULL, result_source TEXT NOT NULL, ever_correct INTEGER NOT NULL DEFAULT 0, ever_incorrect INTEGER NOT NULL DEFAULT 0, correct_version INTEGER, revision INTEGER NOT NULL, problem_version INTEGER NOT NULL, text TEXT NOT NULL, image_ids TEXT NOT NULL, last_at TEXT NOT NULL, UNIQUE(user_id,problem_id));
CREATE TABLE IF NOT EXISTS daily_assignments (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES profiles(id), local_date TEXT NOT NULL, problem_id TEXT NOT NULL REFERENCES problems(id), filters TEXT NOT NULL, completed_at TEXT, UNIQUE(user_id,local_date));
CREATE TABLE IF NOT EXISTS answer_access (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES profiles(id), problem_id TEXT NOT NULL REFERENCES problems(id), created_at TEXT NOT NULL, UNIQUE(user_id,problem_id));
INSERT OR IGNORE INTO schema_migrations VALUES (3);
CREATE TABLE IF NOT EXISTS media_assets (id TEXT PRIMARY KEY, owner_id TEXT REFERENCES profiles(id), purpose TEXT NOT NULL, path TEXT NOT NULL, content_type TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL, problem_id TEXT REFERENCES problems(id), source_path TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS solutions (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES profiles(id), problem_id TEXT NOT NULL REFERENCES problems(id), body TEXT NOT NULL, image_ids TEXT NOT NULL, status TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(user_id,problem_id));
CREATE TABLE IF NOT EXISTS comments (id TEXT PRIMARY KEY, solution_id TEXT NOT NULL REFERENCES solutions(id), user_id TEXT NOT NULL REFERENCES profiles(id), body TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS likes (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES profiles(id), target_id TEXT NOT NULL, kind TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(user_id,target_id,kind));
CREATE TABLE IF NOT EXISTS notifications (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES profiles(id), actor_id TEXT NOT NULL REFERENCES profiles(id), target_id TEXT NOT NULL, event TEXT NOT NULL, is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS moderation_logs (id TEXT PRIMARY KEY, actor_id TEXT NOT NULL REFERENCES profiles(id), target_id TEXT NOT NULL, kind TEXT NOT NULL, action TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rate_limits (id TEXT PRIMARY KEY, started_at TEXT NOT NULL, count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS problem_feedback (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES profiles(id), problem_id TEXT NOT NULL REFERENCES problems(id), problem_version INTEGER NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('incomplete','answer_mismatch','other')), detail TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('pending','resolved','dismissed')), review_note TEXT NOT NULL DEFAULT '', reviewed_by TEXT REFERENCES profiles(id), created_at TEXT NOT NULL, reviewed_at TEXT);
CREATE INDEX IF NOT EXISTS feedback_queue ON problem_feedback(status,created_at);
CREATE INDEX IF NOT EXISTS problems_filter ON problems(status, year, group_name, type);
CREATE INDEX IF NOT EXISTS progress_history ON user_problem_progress(user_id, last_at);
CREATE INDEX IF NOT EXISTS solution_visibility ON solutions(problem_id,status);
CREATE INDEX IF NOT EXISTS comment_visibility ON comments(solution_id,status);
CREATE INDEX IF NOT EXISTS notification_inbox ON notifications(user_id,is_read);

-- The review list is independent of historical results and answer permissions.
CREATE TABLE IF NOT EXISTS user_mistakes (
 id TEXT PRIMARY KEY,
 user_id TEXT NOT NULL REFERENCES profiles(id),
 problem_id TEXT NOT NULL REFERENCES problems(id),
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
 updated_at TEXT NOT NULL,
 UNIQUE(user_id,problem_id)
);
CREATE INDEX IF NOT EXISTS mistakes_active ON user_mistakes(user_id,active,updated_at);
CREATE INDEX IF NOT EXISTS mistakes_problem ON user_mistakes(problem_id);
CREATE TRIGGER IF NOT EXISTS mistake_give_up_insert AFTER INSERT ON answer_access
BEGIN
 INSERT INTO user_mistakes VALUES (NEW.id,NEW.user_id,NEW.problem_id,1,NEW.created_at)
 ON CONFLICT(user_id,problem_id) DO UPDATE SET active=1,updated_at=excluded.updated_at;
END;
CREATE TRIGGER IF NOT EXISTS mistake_give_up_update AFTER UPDATE ON answer_access
BEGIN
 INSERT INTO user_mistakes VALUES (NEW.id,NEW.user_id,NEW.problem_id,1,NEW.created_at)
 ON CONFLICT(user_id,problem_id) DO UPDATE SET active=1,updated_at=excluded.updated_at;
END;
CREATE TRIGGER IF NOT EXISTS mistake_incorrect_insert AFTER INSERT ON user_problem_progress
WHEN NEW.result='incorrect'
BEGIN
 INSERT INTO user_mistakes VALUES (NEW.id,NEW.user_id,NEW.problem_id,1,NEW.last_at)
 ON CONFLICT(user_id,problem_id) DO UPDATE SET active=1,updated_at=excluded.updated_at;
END;
CREATE TRIGGER IF NOT EXISTS mistake_incorrect_update AFTER UPDATE ON user_problem_progress
WHEN NEW.result='incorrect' AND (OLD.result<>NEW.result OR OLD.revision<>NEW.revision)
BEGIN
 INSERT INTO user_mistakes VALUES (NEW.id,NEW.user_id,NEW.problem_id,1,NEW.last_at)
 ON CONFLICT(user_id,problem_id) DO UPDATE SET active=1,updated_at=excluded.updated_at;
END;
-- Preserve mastery on restarts; only seed records that have never been tracked.
INSERT OR IGNORE INTO user_mistakes
 SELECT id,user_id,problem_id,1,last_at FROM user_problem_progress WHERE ever_incorrect=1;
INSERT OR IGNORE INTO user_mistakes
 SELECT id,user_id,problem_id,1,created_at FROM answer_access;
INSERT OR IGNORE INTO schema_migrations VALUES (6);
INSERT OR IGNORE INTO schema_migrations VALUES (7);

CREATE TABLE IF NOT EXISTS announcements (
 id TEXT PRIMARY KEY, author_id TEXT NOT NULL REFERENCES profiles(id),
 title TEXT NOT NULL, body TEXT NOT NULL, published INTEGER NOT NULL DEFAULT 1,
 revision INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS announcement_feed ON announcements(published,created_at DESC,id DESC);
CREATE INDEX IF NOT EXISTS announcement_author ON announcements(author_id);
CREATE TABLE IF NOT EXISTS announcement_reads (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES profiles(id),
 announcement_id TEXT NOT NULL REFERENCES announcements(id), revision INTEGER NOT NULL,
 UNIQUE(user_id,announcement_id)
);
CREATE INDEX IF NOT EXISTS announcement_reads_parent ON announcement_reads(announcement_id);
CREATE TABLE IF NOT EXISTS invite_codes (
 id TEXT PRIMARY KEY REFERENCES profiles(id), code TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS invite_registrations (
 id TEXT PRIMARY KEY REFERENCES profiles(id), inviter_id TEXT NOT NULL REFERENCES profiles(id),
 created_at TEXT NOT NULL, CHECK(id<>inviter_id)
);
CREATE INDEX IF NOT EXISTS invite_registration_owner ON invite_registrations(inviter_id);

-- AI 判分原始结果独立存放，用户自检改判不覆盖 AI 快照。
CREATE TABLE IF NOT EXISTS problem_rubrics (
 problem_id TEXT PRIMARY KEY REFERENCES problems(id),
 answer_hash TEXT NOT NULL,
 points TEXT NOT NULL,
 model TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS problem_grading (
 id TEXT PRIMARY KEY,
 user_id TEXT NOT NULL REFERENCES profiles(id),
 problem_id TEXT NOT NULL REFERENCES problems(id),
 result TEXT NOT NULL,
 score INTEGER NOT NULL,
 max_score INTEGER NOT NULL,
 points TEXT NOT NULL,
 model TEXT NOT NULL,
 problem_version INTEGER NOT NULL,
 transcript TEXT NOT NULL DEFAULT '',
 submission_revision INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL,
 UNIQUE(user_id,problem_id)
);
CREATE INDEX IF NOT EXISTS grading_by_problem ON problem_grading(problem_id);

-- 图片作答转写缓存：同一修订号与同一组图片只转写一次。
CREATE TABLE IF NOT EXISTS submission_transcripts (
 id TEXT PRIMARY KEY,
 user_id TEXT NOT NULL REFERENCES profiles(id),
 problem_id TEXT NOT NULL REFERENCES problems(id),
 revision INTEGER NOT NULL,
 image_ids TEXT NOT NULL,
 text TEXT NOT NULL,
 model TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS transcripts_owner ON submission_transcripts(user_id, problem_id);

-- 模拟卷：一人一卷一行，题目与判分结果按 JSON 保存；交卷前答案不下发。
CREATE TABLE IF NOT EXISTS mock_papers (
 id TEXT PRIMARY KEY,
 user_id TEXT NOT NULL REFERENCES profiles(id),
 subject TEXT NOT NULL,
 title TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'ready',
 blueprint TEXT NOT NULL,
 profile TEXT NOT NULL,
 duration_minutes INTEGER NOT NULL,
 max_score INTEGER NOT NULL,
 score INTEGER NOT NULL DEFAULT 0,
 items TEXT NOT NULL,
 knowledge_summary TEXT NOT NULL DEFAULT '[]',
 submitted_at TEXT,
 model TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS mock_papers_owner ON mock_papers(user_id, created_at DESC);

-- 一题多练：错题的 AI 变式题单独存放，答案在用户查看前不下发。
CREATE TABLE IF NOT EXISTS practice_variants (
 id TEXT PRIMARY KEY,
 user_id TEXT NOT NULL REFERENCES profiles(id),
 problem_id TEXT NOT NULL REFERENCES problems(id),
 subject TEXT NOT NULL,
 type TEXT NOT NULL,
 knowledge_points TEXT NOT NULL DEFAULT '[]',
 question_text TEXT NOT NULL,
 choice_options TEXT NOT NULL DEFAULT '[]',
 multiple INTEGER NOT NULL DEFAULT 0,
 answer_text TEXT NOT NULL,
 correct_options TEXT NOT NULL DEFAULT '[]',
 explanation TEXT NOT NULL DEFAULT '',
 model TEXT NOT NULL DEFAULT '',
 cache_id TEXT,
 source_hash TEXT NOT NULL DEFAULT '',
 reused INTEGER NOT NULL DEFAULT 0,
 result TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL,
 answered_at TEXT
);
CREATE INDEX IF NOT EXISTS variants_owner ON practice_variants(user_id, problem_id, created_at DESC);

-- AI 仿题共享题池：同一道题的生成结果跨用户复用，按源哈希失效。
CREATE TABLE IF NOT EXISTS variant_cache (
 id TEXT PRIMARY KEY,
 problem_id TEXT NOT NULL REFERENCES problems(id),
 source_hash TEXT NOT NULL,
 type TEXT NOT NULL,
 knowledge_points TEXT NOT NULL DEFAULT '[]',
 question_text TEXT NOT NULL,
 choice_options TEXT NOT NULL DEFAULT '[]',
 multiple INTEGER NOT NULL DEFAULT 0,
 answer_text TEXT NOT NULL,
 correct_options TEXT NOT NULL DEFAULT '[]',
 explanation TEXT NOT NULL DEFAULT '',
 model TEXT NOT NULL DEFAULT '',
 use_count INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL,
 last_used_at TEXT
);
CREATE INDEX IF NOT EXISTS variant_cache_lookup ON variant_cache(problem_id, source_hash, type);

-- 学情分析报告缓存：统计每次现算，报告只在数据指纹变化时重新生成。
CREATE TABLE IF NOT EXISTS learning_analyses (
 id TEXT PRIMARY KEY REFERENCES profiles(id),
 fingerprint TEXT NOT NULL,
 stats TEXT NOT NULL,
 report TEXT NOT NULL,
 model TEXT NOT NULL,
 created_at TEXT NOT NULL
);

-- 用户自带 AI 密钥：只存 AES-GCM 密文与末四位掩码，不存明文。
CREATE TABLE IF NOT EXISTS user_ai_keys (
 user_id TEXT PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE,
 ciphertext TEXT NOT NULL,
 hint TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);

-- 英语四六级真题：一张卷拆成若干“答题组”。一组共用一段文章或一段听力音频，
-- 组内保留原卷题号；答案单独存放，提交前不下发。
CREATE TABLE IF NOT EXISTS exam_papers (
 id TEXT PRIMARY KEY,
 level TEXT NOT NULL CHECK(level IN ('cet4','cet6')),
 exam_date TEXT NOT NULL,
 paper_no INTEGER NOT NULL CHECK(paper_no BETWEEN 1 AND 9),
 title TEXT NOT NULL,
 audio_asset_id TEXT REFERENCES media_assets(id),
 source_note TEXT NOT NULL DEFAULT '',
 status TEXT NOT NULL DEFAULT 'published' CHECK(status IN ('draft','published','archived')),
 version INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 UNIQUE(level,exam_date,paper_no)
);
CREATE INDEX IF NOT EXISTS exam_papers_feed ON exam_papers(status,exam_date DESC,paper_no);

CREATE TABLE IF NOT EXISTS exam_sections (
 id TEXT PRIMARY KEY,
 paper_id TEXT NOT NULL REFERENCES exam_papers(id) ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN (
  'writing','listening_news','listening_conversation','listening_passage',
  'banked_cloze','matching','careful_reading','translation'
 )),
 title TEXT NOT NULL,
 subtitle TEXT NOT NULL DEFAULT '',
 instructions TEXT NOT NULL DEFAULT '',
 passage_title TEXT NOT NULL DEFAULT '',
 passage_text TEXT NOT NULL DEFAULT '',
 bank TEXT NOT NULL DEFAULT '[]',
 transcript TEXT NOT NULL DEFAULT '',
 audio_start_ms INTEGER,
 audio_end_ms INTEGER,
 question_count INTEGER NOT NULL DEFAULT 0,
 score REAL NOT NULL DEFAULT 0,
 order_index INTEGER NOT NULL,
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 UNIQUE(paper_id,order_index)
);
CREATE INDEX IF NOT EXISTS exam_sections_kind ON exam_sections(kind,paper_id);
CREATE INDEX IF NOT EXISTS exam_sections_paper ON exam_sections(paper_id,order_index);

CREATE TABLE IF NOT EXISTS exam_questions (
 id TEXT PRIMARY KEY,
 section_id TEXT NOT NULL REFERENCES exam_sections(id) ON DELETE CASCADE,
 number INTEGER NOT NULL CHECK(number BETWEEN 1 AND 999),
 stem TEXT NOT NULL DEFAULT '',
 options TEXT NOT NULL DEFAULT '[]',
 answer_kind TEXT NOT NULL DEFAULT 'choice' CHECK(answer_kind IN ('choice','text')),
 score REAL NOT NULL DEFAULT 1,
 order_index INTEGER NOT NULL,
 created_at TEXT NOT NULL,
 UNIQUE(section_id,number),
 UNIQUE(section_id,order_index)
);
CREATE INDEX IF NOT EXISTS exam_questions_section ON exam_questions(section_id,order_index);

CREATE TABLE IF NOT EXISTS exam_question_answers (
 question_id TEXT PRIMARY KEY REFERENCES exam_questions(id) ON DELETE CASCADE,
 correct_options TEXT NOT NULL DEFAULT '[]',
 answer_text TEXT NOT NULL DEFAULT '',
 explanation TEXT NOT NULL DEFAULT ''
);

-- 一人一组一行：草稿、提交结果和最好成绩共存；重做只清空本次答案。
CREATE TABLE IF NOT EXISTS exam_attempts (
 id TEXT PRIMARY KEY,
 user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
 section_id TEXT NOT NULL REFERENCES exam_sections(id) ON DELETE CASCADE,
 answers TEXT NOT NULL DEFAULT '{}',
 status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','submitted')),
 score REAL NOT NULL DEFAULT 0,
 max_score REAL NOT NULL DEFAULT 0,
 best_score REAL,
 attempt_no INTEGER NOT NULL DEFAULT 1,
 revision INTEGER NOT NULL DEFAULT 1,
 submitted_at TEXT,
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 UNIQUE(user_id,section_id)
);
CREATE INDEX IF NOT EXISTS exam_attempts_owner ON exam_attempts(user_id,updated_at DESC);
INSERT OR IGNORE INTO schema_migrations VALUES (15);

-- 生存模式：单轮挑战主表与开局锁定的有序题目及逐题结算表。
CREATE TABLE IF NOT EXISTS survival_runs (
 id TEXT PRIMARY KEY,
 user_id TEXT NOT NULL REFERENCES profiles(id),
 mode TEXT NOT NULL CHECK(mode IN ('ranked','custom')),
 track_id TEXT NOT NULL DEFAULT '',
 track_label TEXT NOT NULL,
 filters TEXT NOT NULL DEFAULT '{}',
 rule_version TEXT NOT NULL DEFAULT 'v2-all',
 grading_model TEXT NOT NULL DEFAULT '',
 status TEXT NOT NULL CHECK(status IN ('active','finished')),
 end_reason TEXT NOT NULL DEFAULT '',
 hp_half INTEGER NOT NULL,
 max_hp_half INTEGER NOT NULL DEFAULT 20,
 current_index INTEGER NOT NULL DEFAULT 0,
 total_count INTEGER NOT NULL,
 passed_count INTEGER NOT NULL DEFAULT 0,
 settled_count INTEGER NOT NULL DEFAULT 0,
 voided_count INTEGER NOT NULL DEFAULT 0,
 started_at TEXT NOT NULL,
 finished_at TEXT,
 updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS survival_one_active_per_user ON survival_runs(user_id) WHERE status='active';
CREATE INDEX IF NOT EXISTS survival_leaderboard_idx ON survival_runs(mode, track_id, rule_version, status, finished_at DESC);
CREATE INDEX IF NOT EXISTS survival_user_history_idx ON survival_runs(user_id, finished_at DESC);

CREATE TABLE IF NOT EXISTS survival_run_items (
 id TEXT PRIMARY KEY,
 run_id TEXT NOT NULL REFERENCES survival_runs(id) ON DELETE CASCADE,
 seq INTEGER NOT NULL,
 problem_id TEXT NOT NULL REFERENCES problems(id),
 problem_version INTEGER NOT NULL,
 problem_type TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('pending','current','settled','voided')),
 outcome TEXT NOT NULL DEFAULT '',
 hp_delta_half INTEGER NOT NULL DEFAULT 0,
 hp_after_half INTEGER NOT NULL DEFAULT 0,
 submitted_text TEXT NOT NULL DEFAULT '',
 submitted_options TEXT NOT NULL DEFAULT '[]',
 grading_source TEXT NOT NULL DEFAULT '',
 grading_model TEXT NOT NULL DEFAULT '',
 score INTEGER NOT NULL DEFAULT 0,
 max_score INTEGER NOT NULL DEFAULT 1,
 grading_detail TEXT NOT NULL DEFAULT '{}',
 settled_at TEXT,
 UNIQUE(run_id, seq)
);
CREATE INDEX IF NOT EXISTS survival_items_run ON survival_run_items(run_id, seq);
INSERT OR IGNORE INTO schema_migrations VALUES (16);


