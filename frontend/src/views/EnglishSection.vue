<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ArrowLeft,
  Check,
  Headphones,
  Pause,
  Play,
  RotateCcw,
  Volume2,
  X,
} from "lucide-vue-next";
import { api, state, toast, write } from "../api";
import { askConfirm } from "../ui";
import MarkdownContent from "../components/MarkdownContent.vue";
import type {
  EnglishAnswerDetail,
  EnglishAttemptSummary,
  EnglishQuestion,
  EnglishSectionDetail,
} from "../types";

const route = useRoute();
const router = useRouter();
const section = ref<EnglishSectionDetail | null>(null);
const loading = ref(true);
const error = ref("");
const submitting = ref(false);
const saving = ref(false);
const savedHint = ref("");
const answers = reactive<Record<string, string[]>>({});
const revision = ref<number | null>(null);
const hydrating = ref(true);
let saveTimer: ReturnType<typeof setTimeout> | undefined;

const id = computed(() => String(route.params.id || ""));
const submitted = computed(() => !!section.value?.answers);
const questions = computed(() => section.value?.questions || []);
const isCloze = computed(() => section.value?.kind === "banked_cloze");
const isMatching = computed(() => section.value?.kind === "matching");
const isText = computed(
  () =>
    section.value?.kind === "writing" || section.value?.kind === "translation",
);
const usesBank = computed(() => isCloze.value || isMatching.value);
const passage = computed(() =>
  (section.value?.passage_text || "").replace(/\[\[(\d+)\]\]/g, "（$1）______"),
);
const results = computed(() => {
  const map: Record<number, EnglishAnswerDetail> = {};
  for (const item of section.value?.answers || []) map[item.number] = item;
  return map;
});
const answeredCount = computed(
  () => questions.value.filter((question) => hasAnswer(question)).length,
);
const objectiveTotal = computed(() => section.value?.progress?.max_score || 0);
const hasObjective = computed(() => objectiveTotal.value > 0);
const correctCount = computed(
  () =>
    section.value?.answers?.filter((item) => item.correct === true).length || 0,
);
const percent = computed(() => {
  const max = section.value?.progress?.max_score || 0;
  if (!max) return 0;
  return Math.round(((section.value?.progress?.score || 0) / max) * 100);
});
const loginHref = computed(
  () => "/auth?next=" + encodeURIComponent(route.fullPath),
);
const questionNumbers = computed(() =>
  questions.value.map((item) => item.number),
);

const audioEl = ref<HTMLAudioElement | null>(null);
const playing = ref(false);
const currentMs = ref(0);
const durationMs = ref(0);
const speed = ref(1);
const audioFailed = ref(false);
const startMs = computed(() => section.value?.audio?.start_ms || 0);
const endMs = computed(
  () => section.value?.audio?.end_ms || durationMs.value || startMs.value,
);
const elapsedMs = computed(() => Math.max(0, currentMs.value - startMs.value));
const segmentMs = computed(() => Math.max(0, endMs.value - startMs.value));
const audioPercent = computed(() =>
  segmentMs.value
    ? Math.min(100, (elapsedMs.value / segmentMs.value) * 100)
    : 0,
);

const localKey = computed(() => "english-draft:" + id.value);

function hasAnswer(question: EnglishQuestion | undefined) {
  if (!question) return false;
  const value = answers[String(question.number)];
  return !!(value && value.length && value[0]?.trim());
}

function questionByNumber(number: number) {
  return questions.value.find((item) => item.number === number);
}

function chosen(question: EnglishQuestion) {
  return answers[String(question.number)]?.[0] || "";
}

function choose(question: EnglishQuestion, key: string) {
  if (submitted.value) return;
  answers[String(question.number)] = [key];
}

function chooseBank(question: EnglishQuestion, event: Event) {
  if (submitted.value) return;
  const value = (event.target as HTMLSelectElement).value;
  if (value) answers[String(question.number)] = [value];
  else delete answers[String(question.number)];
}

function textValue(question: EnglishQuestion) {
  return answers[String(question.number)]?.[0] || "";
}

function setText(question: EnglishQuestion, event: Event) {
  if (submitted.value) return;
  const value = (event.target as HTMLTextAreaElement).value;
  if (value.trim()) answers[String(question.number)] = [value];
  else delete answers[String(question.number)];
}

function wordCount(question: EnglishQuestion) {
  const text = textValue(question).trim();
  return text ? text.split(/\s+/).length : 0;
}

function optionClass(question: EnglishQuestion, key: string) {
  const result = results.value[question.number];
  if (!result) return chosen(question) === key ? "is-selected" : "";
  if (result.correct_options.includes(key)) return "is-correct";
  if (result.selected.includes(key)) return "is-wrong";
  return "";
}

function questionResult(question: EnglishQuestion | undefined) {
  if (!question) return null;
  return results.value[question.number] || null;
}

function scrollTo(number: number) {
  document
    .getElementById("english-q-" + number)
    ?.scrollIntoView({ behavior: "smooth", block: "center" });
}

function payload() {
  const out: Record<string, string[]> = {};
  for (const question of questions.value) {
    const value = answers[String(question.number)];
    if (value && value.length && value[0]?.trim()) {
      out[String(question.number)] = value;
    }
  }
  return out;
}

function syncAnswers(source: Record<string, string[]> | null | undefined) {
  for (const key of Object.keys(answers)) delete answers[key];
  for (const [key, value] of Object.entries(source || {})) {
    answers[key] = Array.isArray(value) ? [...value] : [String(value)];
  }
}

async function load() {
  loading.value = true;
  error.value = "";
  hydrating.value = true;
  try {
    const data = await api<EnglishSectionDetail>(
      "/english/sections/" + id.value,
    );
    section.value = data;
    syncAnswers(data.saved_answers);
    revision.value =
      data.progress?.status === "draft"
        ? (data.progress.revision ?? null)
        : null;
    if (!state.user) restoreLocal();
    await nextTick();
    setupAudio();
  } catch (exception) {
    error.value = (exception as Error).message;
  } finally {
    loading.value = false;
    hydrating.value = false;
  }
}

function restoreLocal() {
  if (!state.user) {
    try {
      const raw = localStorage.getItem(localKey.value);
      if (raw) syncAnswers(JSON.parse(raw));
    } catch {
      /* ignore malformed local draft */
    }
  }
}

function saveLocal() {
  try {
    const value = payload();
    if (Object.keys(value).length) {
      localStorage.setItem(localKey.value, JSON.stringify(value));
    } else {
      localStorage.removeItem(localKey.value);
    }
  } catch {
    /* private mode can reject storage */
  }
}

async function saveDraft() {
  if (!state.user || submitted.value || hydrating.value) return;
  saving.value = true;
  try {
    const data = await write<EnglishAttemptSummary>(
      "/english/sections/" + id.value + "/draft",
      { answers: payload(), revision: revision.value },
      "PUT",
    );
    revision.value = data.revision ?? null;
    savedHint.value = "草稿已保存";
    setTimeout(() => (savedHint.value = ""), 2500);
    localStorage.removeItem(localKey.value);
  } catch (exception) {
    toast((exception as Error).message, true);
  } finally {
    saving.value = false;
  }
}

async function submit() {
  if (!state.user) {
    await router.push(loginHref.value);
    return;
  }
  if (!section.value || submitting.value) return;
  const missing = questions.value.filter((question) => !hasAnswer(question));
  if (missing.length) {
    const ok = await askConfirm({
      title: `还有 ${missing.length} 题未作答`,
      body: `未作答的题目按错误计算。现在提交吗？`,
      confirmLabel: "继续提交",
    });
    if (!ok) return;
  }
  submitting.value = true;
  try {
    const data = await write<EnglishSectionDetail>(
      "/english/sections/" + id.value + "/submit",
      { answers: payload(), revision: revision.value },
    );
    section.value = data;
    syncAnswers(data.saved_answers);
    revision.value = null;
    localStorage.removeItem(localKey.value);
    toast("已提交，答案和解析已解锁");
    window.scrollTo({ top: 0, behavior: "smooth" });
  } catch (exception) {
    toast((exception as Error).message, true);
  } finally {
    submitting.value = false;
  }
}

async function retry() {
  const ok = await askConfirm({
    title: "再做一次？",
    body: "本次得分会被清空，最好成绩保留。",
    confirmLabel: "重新开始",
  });
  if (!ok) return;
  try {
    const data = await api<EnglishSectionDetail>(
      "/english/sections/" + id.value + "/retry",
      { method: "POST" },
    );
    section.value = data;
    syncAnswers({});
    revision.value = data.progress?.revision ?? null;
    hydrating.value = false;
    window.scrollTo({ top: 0, behavior: "smooth" });
  } catch (exception) {
    toast((exception as Error).message, true);
  }
}

function setupAudio() {
  const element = audioEl.value;
  if (!element) return;
  element.playbackRate = speed.value;
  if (element.readyState >= 1) onLoaded();
}

function onLoaded() {
  const element = audioEl.value;
  if (!element) return;
  durationMs.value = (element.duration || 0) * 1000;
  if (
    currentMs.value < startMs.value ||
    currentMs.value >= endMs.value ||
    !currentMs.value
  ) {
    element.currentTime = startMs.value / 1000;
    currentMs.value = startMs.value;
  }
}

function toggleAudio() {
  const element = audioEl.value;
  if (!element) return;
  if (playing.value) {
    element.pause();
    return;
  }
  if (currentMs.value < startMs.value || currentMs.value >= endMs.value - 200) {
    element.currentTime = startMs.value / 1000;
  }
  element.playbackRate = speed.value;
  element.play().catch(() => {
    audioFailed.value = true;
  });
}

function onTimeUpdate() {
  const element = audioEl.value;
  if (!element) return;
  currentMs.value = element.currentTime * 1000;
  if (currentMs.value >= endMs.value) {
    element.pause();
    element.currentTime = endMs.value / 1000;
    currentMs.value = endMs.value;
  }
}

function replay() {
  const element = audioEl.value;
  if (!element) return;
  element.currentTime = startMs.value / 1000;
  element.play().catch(() => (audioFailed.value = true));
}

function seekAudio(event: MouseEvent) {
  const element = audioEl.value;
  if (!element || !segmentMs.value) return;
  const rect = (event.currentTarget as HTMLElement).getBoundingClientRect();
  const ratio = Math.min(
    1,
    Math.max(0, (event.clientX - rect.left) / rect.width),
  );
  const target = startMs.value + ratio * segmentMs.value;
  element.currentTime = target / 1000;
  currentMs.value = target;
}

function cycleSpeed() {
  const options = [0.75, 1, 1.25, 1.5];
  const index = options.indexOf(speed.value);
  speed.value = options[(index + 1) % options.length];
  if (audioEl.value) audioEl.value.playbackRate = speed.value;
}

function format(ms: number) {
  const seconds = Math.max(0, Math.round(ms / 1000));
  const minutes = Math.floor(seconds / 60);
  return `${minutes}:${String(seconds % 60).padStart(2, "0")}`;
}

function dateLabel(value: string) {
  return value.replace("-", ".");
}

watch(
  answers,
  () => {
    if (hydrating.value || submitted.value || !section.value) return;
    if (state.user) {
      clearTimeout(saveTimer);
      saveTimer = setTimeout(saveDraft, 900);
    } else {
      saveLocal();
    }
  },
  { deep: true },
);

onMounted(load);
onBeforeUnmount(() => {
  clearTimeout(saveTimer);
  audioEl.value?.pause();
});
</script>

<template>
  <div v-if="loading" class="english-shell">
    <div class="loading-panel">正在加载答题组…</div>
  </div>
  <div v-else-if="error" class="english-shell">
    <div class="empty-state" role="alert">
      <span class="empty-mark" aria-hidden="true">!</span>
      <h2 class="empty-title">试题暂时无法打开</h2>
      <p class="empty-copy">{{ error }}</p>
      <div class="inline">
        <button class="btn btn-primary" type="button" @click="load">
          重新加载
        </button>
        <RouterLink to="/english" class="btn btn-secondary"
          >返回列表</RouterLink
        >
      </div>
    </div>
  </div>
  <div
    v-else-if="section"
    class="english-shell"
    :class="'english-shell--' + section.part"
  >
    <header class="english-paper-head">
      <div class="english-paper-head-main">
        <RouterLink to="/english" class="back-link">
          <ArrowLeft :size="14" /> 英语四六级
        </RouterLink>
        <div class="english-paper-badges">
          <span class="english-part-badge" :class="'is-' + section.part">
            {{ section.kind_name }}
          </span>
          <span class="tag tag-ghost">{{ section.level_short }}</span>
          <span class="tag tag-ghost">{{ dateLabel(section.exam_date) }}</span>
          <span class="tag tag-ghost">第{{ section.paper_no }}套</span>
        </div>
        <h1 class="english-paper-title">{{ section.paper_title }}</h1>
        <p class="english-paper-sub">
          {{ section.title }} · {{ section.subtitle }} · 共
          {{ section.question_count }} 题
        </p>
      </div>
      <div class="english-paper-head-side">
        <template v-if="submitted && section.progress">
          <span
            v-if="section.progress.max_score > 0"
            class="english-score-pill"
          >
            {{ section.progress.score
            }}<small>/{{ section.progress.max_score }}</small>
          </span>
          <span v-else class="english-draft-pill">已完成</span>
          <span class="english-score-caption">
            {{
              section.progress.max_score > 0 ? "本次得分" : "主观题不自动判分"
            }}
          </span>
        </template>
        <span
          v-else-if="section.progress?.status === 'draft'"
          class="english-draft-pill"
        >
          草稿 · 已答 {{ answeredCount }}/{{ section.question_count }}
        </span>
        <span v-else class="english-draft-pill">未作答</span>
      </div>
    </header>

    <template v-if="section.audio">
      <section class="english-audio" aria-label="听力播放器">
        <audio
          ref="audioEl"
          :src="section.audio.url"
          preload="metadata"
          @loadedmetadata="onLoaded"
          @timeupdate="onTimeUpdate"
          @play="playing = true"
          @pause="playing = false"
          @error="audioFailed = true"
        ></audio>
        <div class="english-audio-top">
          <span class="english-audio-icon" aria-hidden="true"
            ><Headphones :size="18"
          /></span>
          <div class="english-audio-copy">
            <strong>听力播放</strong>
            <span>{{ section.subtitle }} · {{ format(segmentMs) }}</span>
          </div>
          <button
            class="english-audio-speed"
            type="button"
            :title="`播放速度 ${speed} 倍`"
            @click="cycleSpeed"
          >
            {{ speed }}×
          </button>
        </div>
        <div class="english-audio-controls">
          <button
            class="english-audio-play"
            type="button"
            :aria-label="playing ? '暂停' : '播放'"
            @click="toggleAudio"
          >
            <Pause v-if="playing" :size="20" />
            <Play v-else :size="20" />
          </button>
          <span class="english-audio-time">{{ format(elapsedMs) }}</span>
          <button
            class="english-audio-track"
            type="button"
            aria-label="拖动播放进度"
            @click="seekAudio"
          >
            <span
              class="english-audio-fill"
              :style="{ width: audioPercent + '%' }"
            ></span>
          </button>
          <span class="english-audio-time">{{ format(segmentMs) }}</span>
          <button
            class="english-audio-replay"
            type="button"
            title="从头重放本段"
            aria-label="从头重放本段"
            @click="replay"
          >
            <RotateCcw :size="16" />
          </button>
        </div>
        <p v-if="audioFailed" class="english-audio-error">
          <Volume2 :size="14" /> 音频暂时无法播放，可先阅读题目或稍后重试。
        </p>
      </section>
    </template>

    <div class="english-layout">
      <main class="english-main">
        <section v-if="section.instructions" class="english-instructions">
          <span class="eyebrow">Directions</span>
          <p>{{ section.instructions }}</p>
        </section>

        <section v-if="section.passage_text" class="english-passage-card">
          <h2 v-if="section.passage_title" class="english-passage-title">
            {{ section.passage_title }}
          </h2>
          <MarkdownContent :source="passage" />
        </section>

        <section
          v-if="isCloze && section.bank.length"
          class="english-bank"
          aria-label="词库"
        >
          <span class="eyebrow">Word bank</span>
          <div class="english-bank-grid">
            <span
              v-for="option in section.bank"
              :key="option.key"
              class="english-bank-item"
            >
              <b>{{ option.key }}</b> {{ option.text }}
            </span>
          </div>
        </section>

        <section
          v-if="isMatching && section.bank.length"
          class="english-bank english-bank--letters"
          aria-label="段落字母"
        >
          <span class="eyebrow">Paragraphs</span>
          <div class="english-letter-grid">
            <span
              v-for="option in section.bank"
              :key="option.key"
              class="english-letter"
              :title="option.text"
            >
              {{ option.key }}
            </span>
          </div>
          <p class="english-bank-note">
            按文章段落字母作答，同一段落可以重复选择。
          </p>
        </section>

        <section class="english-questions" aria-label="题目">
          <article
            v-for="question in questions"
            :id="'english-q-' + question.number"
            :key="question.id"
            class="english-question"
            :class="{
              'is-correct': questionResult(question)?.correct === true,
              'is-wrong': questionResult(question)?.correct === false,
            }"
          >
            <div class="english-question-head">
              <span
                v-if="question.answer_kind !== 'text'"
                class="english-question-number"
                >{{ question.number }}</span
              >
              <div class="english-question-stem">
                <template v-if="question.stem">{{ question.stem }}</template>
                <template v-else-if="section.part === 'listening'">
                  听音频后选择最佳答案。
                </template>
                <template v-else-if="usesBank">
                  从词库中选择最合适的一项。
                </template>
                <template v-else-if="question.answer_kind === 'choice'">
                  选择最佳答案。
                </template>
              </div>
              <span
                v-if="questionResult(question)"
                class="english-question-mark"
                :class="questionResult(question)?.correct ? 'is-ok' : 'is-no'"
                :aria-label="
                  questionResult(question)?.correct ? '答对' : '答错'
                "
              >
                <Check v-if="questionResult(question)?.correct" :size="15" />
                <X v-else :size="15" />
              </span>
            </div>

            <div
              v-if="question.answer_kind === 'text'"
              class="english-text-answer"
            >
              <textarea
                class="english-textarea"
                :value="textValue(question)"
                :readonly="submitted"
                maxlength="6000"
                :placeholder="
                  section.kind === 'writing' ? '在这里写作文…' : '在这里写译文…'
                "
                rows="8"
                @input="setText(question, $event)"
              ></textarea>
              <span class="english-word-count"
                >{{ wordCount(question) }} words</span
              >
              <div v-if="submitted" class="english-reference">
                <span class="eyebrow"
                  >参考{{ section.kind === "writing" ? "范文" : "译文" }}</span
                >
                <div class="english-reference-body">
                  {{ questionResult(question)?.answer_text }}
                </div>
              </div>
            </div>

            <div v-else-if="usesBank" class="english-bank-choice">
              <select
                class="select english-bank-select"
                :value="chosen(question)"
                :disabled="submitted"
                @change="chooseBank(question, $event)"
              >
                <option value="">选择答案</option>
                <option
                  v-for="option in section.bank"
                  :key="option.key"
                  :value="option.key"
                >
                  {{ option.key }}{{ isCloze ? ". " + option.text : "" }}
                </option>
              </select>
              <span
                v-if="questionResult(question)"
                class="english-bank-correct"
                :class="questionResult(question)?.correct ? 'is-ok' : 'is-no'"
              >
                正确答案
                {{ questionResult(question)?.correct_options.join("") }}
              </span>
            </div>

            <div v-else class="english-options">
              <button
                v-for="option in question.options"
                :key="option.key"
                type="button"
                class="english-option"
                :class="optionClass(question, option.key)"
                :disabled="submitted"
                :aria-pressed="chosen(question) === option.key"
                @click="choose(question, option.key)"
              >
                <span class="english-option-key">{{ option.key }}</span>
                <span class="english-option-text">{{ option.text }}</span>
              </button>
            </div>

            <div
              v-if="questionResult(question)?.explanation"
              class="english-explanation"
            >
              <span class="eyebrow">解析</span>
              <p>{{ questionResult(question)?.explanation }}</p>
            </div>
          </article>
        </section>

        <section
          v-if="submitted && section.transcript"
          class="english-transcript-card"
        >
          <details>
            <summary>听力原文</summary>
            <div class="english-transcript">{{ section.transcript }}</div>
          </details>
        </section>
      </main>

      <aside class="english-side" aria-label="答题卡与提交">
        <div class="english-side-panel">
          <div class="english-side-head">
            <span class="eyebrow">答题卡</span>
            <span class="english-side-count"
              >{{ answeredCount }}/{{ questions.length }}</span
            >
          </div>
          <div class="english-sheet">
            <button
              v-for="number in questionNumbers"
              :key="number"
              type="button"
              class="english-sheet-cell"
              :class="{
                'is-answered': hasAnswer(questionByNumber(number)),
                'is-correct':
                  questionResult(questionByNumber(number))?.correct === true,
                'is-wrong':
                  questionResult(questionByNumber(number))?.correct === false,
              }"
              @click="scrollTo(number)"
            >
              {{ number }}
            </button>
          </div>

          <template v-if="!submitted">
            <button
              v-if="state.user"
              class="btn btn-primary btn-block"
              type="button"
              :disabled="submitting"
              @click="submit"
            >
              {{ submitting ? "判分中…" : "提交本组" }}
            </button>
            <RouterLink
              v-else
              :to="loginHref"
              class="btn btn-primary btn-block"
            >
              登录后提交并保存成绩
            </RouterLink>
            <p class="english-side-note">
              <template v-if="state.user">
                {{
                  saving
                    ? "正在保存草稿…"
                    : savedHint || "作答会自动保存草稿，提交后解锁答案和解析。"
                }}
              </template>
              <template v-else>
                现在可以先作答；登录后提交并保存成绩，答案仍只在你提交后显示。
              </template>
            </p>
          </template>

          <template v-else>
            <div class="english-result">
              <div
                v-if="hasObjective"
                class="english-result-ring"
                :style="{ '--pct': percent + '%' }"
              >
                <span>{{ percent }}<small>%</small></span>
              </div>
              <div class="english-result-copy">
                <strong v-if="hasObjective">
                  {{ correctCount }}/{{ objectiveTotal }} 题正确
                </strong>
                <strong v-else>本组已完成</strong>
                <span
                  v-if="section.progress?.best_score != null && hasObjective"
                >
                  最好成绩 {{ section.progress.best_score }}/{{
                    objectiveTotal
                  }}
                </span>
                <span v-if="!hasObjective">
                  主观题不自动判分，参考范文/译文已解锁
                </span>
              </div>
            </div>
            <button
              class="btn btn-secondary btn-block"
              type="button"
              @click="retry"
            >
              <RotateCcw :size="15" /> 再做一次
            </button>
            <RouterLink to="/english" class="text-btn english-side-link">
              返回答题组列表
            </RouterLink>
          </template>
        </div>
      </aside>
    </div>
  </div>
</template>
