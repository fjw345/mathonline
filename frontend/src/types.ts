export interface ImageAsset {
  id: string;
  url: string;
  width: number;
  height: number;
}
export interface User {
  id: string;
  nickname: string;
  email: string;
  role: "user" | "admin" | "moderator";
  avatar_url?: string;
}
export interface AiGradingBox {
  image: number;
  x: number;
  y: number;
  w: number;
  h: number;
}
export interface AiGradingPoint {
  point: string;
  hit: boolean;
  note: string;
  box?: AiGradingBox;
}
export interface AiGrading {
  result: "correct" | "incorrect";
  score: number;
  max_score: number;
  points: AiGradingPoint[];
  model: string;
  transcript?: string;
  created_at: string;
}
export interface AiKeyStatus {
  mode: "public" | "personal";
  provider: string;
  model: string;
  vision_model: string;
  public_available: boolean;
  public_model: string;
  configured: boolean;
  hint: string;
  updated_at: string;
  encryption_ready: boolean;
  reason: string;
  available: boolean;
}
export interface Progress {
  result: "pending" | "correct" | "incorrect";
  result_source: string;
  ai_grading?: AiGrading | null;
  ever_correct: boolean;
  ever_incorrect: boolean;
  revision: number;
  problem_version: number;
  text: string;
  image_ids: string[];
  images: ImageAsset[];
  outdated: boolean;
  can_publish: boolean;
  last_at: string;
}
export interface Source {
  id: string;
  name: string;
  source_url: string;
  rights_note: string;
  verified: boolean;
}
export interface Answer {
  images: ImageAsset[];
  text: string;
  correct_options: string[];
  provenance: string;
}
export interface KnowledgePoint {
  code: string;
  name: string;
  domain: string;
}
export interface KnowledgeFilterOption extends KnowledgePoint {
  count: number;
}
export interface Problem {
  id: string;
  source_id: string;
  title: string;
  type: string;
  year: number;
  group_name: string;
  subject: string;
  tags: string[];
  knowledge_points: KnowledgePoint[];
  knowledge_codes?: string[];
  difficulty?: number | null;
  status: string;
  version: number;
  question_images: ImageAsset[];
  question_text: string;
  choice_options: string[];
  multiple: boolean;
  progress: Progress | null;
  answer_unlocked?: boolean;
  liked: boolean;
  source: Source;
  grading_mode: string;
  verified: boolean;
  answer_verified: boolean;
  answer?: Answer;
}
export interface Solution {
  id: string;
  user_id: string;
  problem_id: string;
  body: string;
  images: ImageAsset[];
  status: string;
  version: number;
  author: string;
  author_avatar_url?: string;
  likes: number;
  liked: boolean;
  created_at: string;
  image_ids: string[];
}
export interface Comment {
  id: string;
  body: string;
  status: string;
  author: string;
  created_at: string;
}
export interface ForumPost {
  id: string;
  author: string;
  author_avatar_url?: string;
  body: string;
  images: ImageAsset[];
  created_at: string;
  updated_at: string;
  problem: Pick<Problem, "id" | "title" | "type" | "year" | "tags">;
}
export interface Notification {
  id: string;
  event: string;
  is_read: boolean;
  created_at: string;
  target_id: string;
}
export interface Announcement {
  id: string;
  title: string;
  body: string;
  published: boolean;
  revision: number;
  created_at: string;
  updated_at: string;
  is_read: boolean;
}
export interface ProblemFeedback {
  id: string;
  problem_id: string;
  problem_version: number;
  problem_title: string;
  current_version: number;
  kind: "incomplete" | "answer_mismatch" | "other";
  detail: string;
  status: "pending" | "resolved" | "dismissed";
  review_note: string;
  reporter: string;
  reviewer: string | null;
  created_at: string;
  reviewed_at: string | null;
}
export interface KnowledgeStat {
  code: string;
  name: string;
  domain: string;
  attempts: number;
  correct: number;
  incorrect: number;
  pending: number;
  mistakes: number;
  graded: number;
  accuracy: number | null;
  weakness: number;
}
export interface DomainStat {
  domain: string;
  name: string;
  attempts: number;
  correct: number;
  incorrect: number;
  accuracy: number | null;
}
export interface AnalysisTotals {
  practiced: number;
  correct: number;
  incorrect: number;
  pending: number;
  mistakes: number;
}
export interface VariantTotals {
  practiced: number;
  correct: number;
  incorrect: number;
}
export interface MockScore {
  paper_id: string;
  subject: string;
  title: string;
  score: number;
  max_score: number;
  submitted_at: string | null;
  knowledge: { code: string; name: string; score: number; max: number }[];
}
export interface AnalysisStats {
  totals: AnalysisTotals;
  variant_totals: VariantTotals;
  knowledge: KnowledgeStat[];
  weakest: KnowledgeStat[];
  strengths: KnowledgeStat[];
  domains: DomainStat[];
  mock: MockScore[];
  fingerprint: string;
}
export interface AnalysisReportItem {
  code: string;
  name: string;
  reason: string;
  suggestion?: string;
}
export interface AnalysisReport {
  summary: string;
  strengths: AnalysisReportItem[];
  weaknesses: AnalysisReportItem[];
  plan: string[];
  model?: string;
  created_at?: string;
}
export interface Analysis {
  stats: AnalysisStats;
  report: AnalysisReport | null;
  available: boolean;
  reason: string;
}
export interface MockKnowledge {
  code: string;
  name: string;
  count: number;
  weight: number;
}
export interface MockSubject {
  subject: string;
  problems: number;
  years: number[];
  type_mix: Record<string, number>;
  difficulty: { mean: number; sample: number };
  knowledge: MockKnowledge[];
  ready: boolean;
}
export interface MockSubjectsResponse {
  subjects: MockSubject[];
  ai: boolean;
  ai_key: boolean;
}
export interface MockItem {
  id: string;
  position: number;
  type: string;
  knowledge_points: string[];
  difficulty: number;
  points: number;
  origin: "bank" | "ai";
  question_text: string;
  choice_options: string[];
  multiple: boolean;
  model: string;
  result: "" | "correct" | "incorrect" | "pending";
  score: number;
  answer_text?: string;
  correct_options?: string[];
  explanation?: string;
  feedback?: string;
  my_text?: string;
  my_options?: string[];
  my_images?: ImageAsset[];
}
export interface MockBlueprintSection {
  type: string;
  count: number;
  points_each: number;
  knowledge: string[];
  note: string;
}
export interface MockBlueprint {
  title?: string;
  duration_minutes?: number;
  sections: MockBlueprintSection[];
  emphasis?: { code: string; name: string; reason: string }[];
  rationale?: string;
  source?: string;
  model?: string;
}
export interface MockProfileSummary {
  years?: number[];
  problems?: number;
  type_mix?: Record<string, number>;
  knowledge?: MockKnowledge[];
  difficulty?: { mean: number; sample: number };
  welcome?: string;
}
export interface MockPaper {
  id: string;
  subject: string;
  title: string;
  status: "ready" | "submitted";
  blueprint: MockBlueprint;
  profile: MockProfileSummary;
  duration_minutes: number;
  max_score: number;
  score: number;
  items: MockItem[];
  knowledge_summary: {
    code: string;
    name: string;
    score: number;
    max: number;
    correct: number;
    count: number;
  }[];
  submitted_at: string | null;
  model: string;
  created_at: string;
  ai_items: number;
}
export interface MockPaperSummary {
  id: string;
  subject: string;
  title: string;
  status: "ready" | "submitted";
  score: number;
  max_score: number;
  duration_minutes: number;
  ai_items: number;
  created_at: string;
  submitted_at: string | null;
}
export interface Variant {
  id: string;
  problem_id: string;
  subject: string;
  type: string;
  knowledge_points: KnowledgePoint[];
  question_text: string;
  choice_options: string[];
  multiple: boolean;
  model: string;
  pooled?: boolean;
  result: "" | "correct" | "incorrect";
  created_at: string;
  answered_at: string | null;
  answer_text?: string;
  correct_options?: string[];
  explanation?: string;
}

export interface EnglishAudio {
  url: string;
  start_ms: number;
  end_ms: number | null;
}

export interface EnglishAttemptSummary {
  status: "draft" | "submitted";
  score: number;
  max_score: number;
  best_score: number | null;
  revision?: number;
  submitted_at: string | null;
}

export interface EnglishSectionSummary {
  id: string;
  paper_id: string;
  paper_title: string;
  level: "cet4" | "cet6";
  level_name: string;
  level_short: string;
  exam_date: string;
  paper_no: number;
  kind: string;
  kind_name: string;
  part: string;
  part_name: string;
  title: string;
  subtitle: string;
  question_count: number;
  score: number;
  audio: EnglishAudio | null;
  progress: EnglishAttemptSummary | null;
}

export interface EnglishOption {
  key: string;
  text: string;
}

export interface EnglishQuestion {
  id: string;
  number: number;
  stem: string;
  options: EnglishOption[];
  answer_kind: "choice" | "text";
  score: number;
}

export interface EnglishAnswerDetail {
  number: number;
  question_id: string;
  selected: string[];
  answer_kind: "choice" | "text";
  correct: boolean | null;
  correct_options: string[];
  answer_text: string;
  explanation: string;
  score: number;
}

export interface EnglishSectionDetail extends EnglishSectionSummary {
  instructions: string;
  passage_title: string;
  passage_text: string;
  bank: EnglishOption[];
  questions: EnglishQuestion[];
  saved_answers: Record<string, string[]>;
  answers: EnglishAnswerDetail[] | null;
  transcript: string;
}

export interface EnglishTypeOption {
  code: string;
  name: string;
  short: string;
  part: string;
  count: number;
}

export interface EnglishCatalog {
  total_papers: number;
  total_sections: number;
  total_questions: number;
  practiced_sections: number;
  levels: { code: string; name: string; short: string; count: number }[];
  parts: { code: string; name: string; count: number }[];
  types: EnglishTypeOption[];
  years: { value: string; label: string; count: number }[];
  papers: {
    id: string;
    level: string;
    level_short: string;
    exam_date: string;
    paper_no: number;
    title: string;
    section_count: number;
    question_count: number;
  }[];
}

export interface EnglishAttemptItem extends EnglishSectionSummary {
  progress: EnglishAttemptSummary;
}

export interface SurvivalRun {
  id: string;
  mode: "ranked" | "custom";
  track_id: string;
  track_label: string;
  filters: Record<string, string>;
  rule_version: string;
  grading_model: string;
  status: "active" | "finished";
  end_reason: "" | "hp_zero" | "exhausted" | "abandoned";
  hp_half: number;
  max_hp_half: number;
  hp: number;
  max_hp: number;
  current_index: number;
  total_count: number;
  passed_count: number;
  settled_count: number;
  voided_count: number;
  accuracy: number | null;
  started_at: string;
  finished_at: string | null;
  updated_at: string;
}

export interface SurvivalTrack {
  id: string;
  label: string;
  description: string;
  types: string[];
  total_count: number;
  choice_count: number;
  blank_count: number;
  solution_count: number;
  ready: boolean;
  needs_ai: boolean;
  best_run: SurvivalRun | null;
}

export interface SurvivalGradingDetail {
  mode?: string;
  points?: AiGradingPoint[];
  transcript?: string;
  image_ids?: string[];
}

export interface SurvivalAnswer {
  text: string;
  correct_options: string[];
  images: ImageAsset[];
  provenance: string;
}

export interface SurvivalItem {
  id: string;
  seq: number;
  problem_id: string;
  problem_version: number;
  problem_type: "choice" | "blank" | "solution";
  status: "pending" | "current" | "settled" | "voided";
  outcome: "" | "correct" | "partial" | "incorrect" | "give_up";
  hp_delta_half: number;
  hp_delta: number;
  hp_after_half: number;
  hp_after: number;
  submitted_text: string;
  submitted_options: string[];
  submitted_images?: ImageAsset[];
  grading_source: "" | "choice" | "algorithm" | "ai" | "give_up";
  grading_model: string;
  score: number;
  max_score: number;
  grading_detail: SurvivalGradingDetail;
  settled_at: string | null;
  title: string;
  year: number;
  tags: string[];
  knowledge_points: KnowledgePoint[];
  question_text: string;
  choice_options: string[];
  multiple: boolean;
  answer?: SurvivalAnswer;
}

export interface SurvivalOverview {
  rule_version: string;
  initial_hp: number;
  max_hp: number;
  min_candidates: number;
  public_ai_available: boolean;
  public_vision_available: boolean;
  public_ai_reason: string;
  public_model: string;
  user_ai_available: boolean;
  tracks: SurvivalTrack[];
  active_run: SurvivalRun | null;
  recent_runs: SurvivalRun[];
  catalog: {
    total: number;
    years: number[];
    tags: string[];
    knowledge: KnowledgeFilterOption[];
  };
}

export interface SurvivalRunDetail {
  run: SurvivalRun;
  ranked_eligible: boolean;
  items: SurvivalItem[];
}

export interface SurvivalSubmitResponse {
  available: boolean;
  voided: boolean;
  reason: string;
  run: SurvivalRun;
  item: SurvivalItem;
  answer: SurvivalAnswer | null;
}

export interface SurvivalLeaderboardEntry {
  rank: number;
  user_id: string;
  nickname: string;
  avatar_url: string;
  passed_count: number;
  settled_count: number;
  accuracy: number;
  hp: number;
  max_hp: number;
  end_reason: string;
  finished_at: string;
  is_me: boolean;
}

export interface SurvivalLeaderboardResponse {
  track: { id: string; label: string; description: string };
  period: "week" | "month" | "all";
  rule_version: string;
  total: number;
  items: SurvivalLeaderboardEntry[];
  my_entry: SurvivalLeaderboardEntry | null;
}
