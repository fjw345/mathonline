<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { ArrowRight, Headphones, Search } from "lucide-vue-next";
import { api } from "../api";
import type {
  EnglishAttemptItem,
  EnglishCatalog,
  EnglishSectionSummary,
} from "../types";
import Pagination from "../components/Pagination.vue";

const catalog = ref<EnglishCatalog>({
  total_papers: 0,
  total_sections: 0,
  total_questions: 0,
  practiced_sections: 0,
  levels: [],
  parts: [],
  types: [],
  years: [],
  papers: [],
});
const items = ref<EnglishSectionSummary[]>([]);
const attempts = ref<EnglishAttemptItem[]>([]);
const total = ref(0);
const loading = ref(true);
const error = ref("");
const page = ref(1);
const level = ref("");
const kind = ref("");
const year = ref("");
const search = ref("");

const pages = computed(() => Math.max(1, Math.ceil(total.value / 12)));
const filtering = computed(
  () => !!(level.value || kind.value || year.value || search.value),
);
const types = computed(() =>
  catalog.value.types.filter((item) => item.count > 0),
);
const years = computed(() => catalog.value.years);
let requestId = 0;
let controller: AbortController | undefined;

function params() {
  const query = new URLSearchParams({ page: String(page.value) });
  if (level.value) query.set("level", level.value);
  if (kind.value) query.set("kind", kind.value);
  if (year.value) query.set("year", year.value);
  if (search.value.trim()) query.set("q", search.value.trim());
  return query;
}

async function load() {
  const id = ++requestId;
  controller?.abort();
  controller = new AbortController();
  const signal = AbortSignal.any([
    controller.signal,
    AbortSignal.timeout(20000),
  ]);
  loading.value = true;
  error.value = "";
  try {
    const data = await api("/english/sections?" + params(), { signal });
    if (id === requestId) {
      items.value = data.items;
      total.value = data.total;
    }
  } catch (exception) {
    if (id === requestId) error.value = (exception as Error).message;
  } finally {
    if (id === requestId) loading.value = false;
  }
}

async function loadCatalog() {
  try {
    catalog.value = await api("/english/catalog");
  } catch (exception) {
    error.value = (exception as Error).message;
    return;
  }
  try {
    attempts.value = (await api("/english/attempts")).items.slice(0, 4);
  } catch {
    attempts.value = [];
  }
}

onMounted(async () => {
  await Promise.all([load(), loadCatalog()]);
});

watch([level, kind, year], () => {
  if (page.value !== 1) page.value = 1;
  else void load();
});
watch(page, load);

function applySearch() {
  if (page.value !== 1) page.value = 1;
  else void load();
}
function reset() {
  const needsLoad =
    !level.value &&
    !kind.value &&
    !year.value &&
    !search.value &&
    page.value === 1;
  level.value = "";
  kind.value = "";
  year.value = "";
  search.value = "";
  page.value = 1;
  if (needsLoad) void load();
}
function dateLabel(value: string) {
  return value.replace("-", ".");
}
function durationLabel(item: EnglishSectionSummary) {
  if (!item.audio) return "";
  const start = item.audio.start_ms || 0;
  const end = item.audio.end_ms || start;
  const minutes = Math.max(1, Math.round((end - start) / 60000));
  return `听力 ${minutes} 分钟`;
}
function scoreLabel(item: EnglishSectionSummary) {
  if (!item.progress) return "";
  if (item.progress.status === "draft") return "有草稿";
  const max = item.progress.max_score || item.question_count;
  return `得分 ${item.progress.score}/${max}`;
}
</script>

<template>
  <section class="english-hero">
    <div class="english-hero-copy">
      <span class="eyebrow">CET · 真题分组训练</span>
      <h1 class="english-hero-title">四六级真题<br /><em>一组一组做</em></h1>
      <p class="english-hero-lead">
        阅读一篇一组、听力一大题一组，保留原卷题号与听力原文。按题型挑，做完一组再看答案。
      </p>
      <div class="english-hero-actions">
        <button
          class="btn btn-primary"
          type="button"
          @click="kind = 'listening_news'"
        >
          <Headphones :size="16" /> 从听力开始
        </button>
        <button
          class="btn btn-secondary"
          type="button"
          @click="kind = 'careful_reading'"
        >
          仔细阅读 <ArrowRight :size="16" />
        </button>
      </div>
      <dl class="english-stats">
        <div>
          <dt>试卷</dt>
          <dd>{{ catalog.total_papers }}</dd>
        </div>
        <div>
          <dt>答题组</dt>
          <dd>{{ catalog.total_sections }}</dd>
        </div>
        <div>
          <dt>题目</dt>
          <dd>{{ catalog.total_questions }}</dd>
        </div>
        <div>
          <dt>已提交</dt>
          <dd>{{ catalog.practiced_sections }}</dd>
        </div>
      </dl>
    </div>
    <aside class="english-hero-panel" aria-label="最近完成">
      <div class="english-panel-head">
        <span class="eyebrow">最近完成</span>
        <RouterLink to="/english" class="text-btn">全部</RouterLink>
      </div>
      <template v-if="attempts.length">
        <RouterLink
          v-for="item in attempts"
          :key="item.id"
          :to="'/english/' + item.id"
          class="english-recent"
        >
          <span class="english-recent-main">
            <strong>{{ item.kind_name }}</strong>
            <span>{{ item.paper_title }}</span>
          </span>
          <span class="english-recent-score">
            {{ item.progress.score }}/{{
              item.progress.max_score || item.question_count
            }}
          </span>
        </RouterLink>
      </template>
      <p v-else class="english-panel-empty">
        还没有提交记录。先挑一组听力试试。
      </p>
    </aside>
  </section>

  <section class="english-filter-bar" aria-label="题型筛选">
    <div class="english-levels" role="group" aria-label="级别">
      <button
        type="button"
        class="english-level"
        :class="{ 'is-active': level === '' }"
        @click="level = ''"
      >
        全部级别
      </button>
      <button
        v-for="item in catalog.levels"
        :key="item.code"
        type="button"
        class="english-level"
        :class="{ 'is-active': level === item.code }"
        @click="level = item.code"
      >
        {{ item.short }} <span>{{ item.count }}</span>
      </button>
    </div>
    <div class="english-types" role="group" aria-label="题型">
      <button
        type="button"
        class="english-type"
        :class="{ 'is-active': kind === '' }"
        @click="kind = ''"
      >
        全部题型
      </button>
      <button
        v-for="item in types"
        :key="item.code"
        type="button"
        class="english-type"
        :class="[
          'english-type--' + item.part,
          { 'is-active': kind === item.code },
        ]"
        @click="kind = item.code"
      >
        {{ item.short }} <span>{{ item.count }}</span>
      </button>
    </div>
  </section>

  <section class="english-list-section" aria-labelledby="englishListTitle">
    <div class="english-list-head">
      <h2 id="englishListTitle">
        答题组 <span class="count">{{ total }}</span>
      </h2>
      <div class="english-list-tools">
        <label class="english-year">
          <select v-model="year" class="select" aria-label="考试年月">
            <option value="">全部考试</option>
            <option v-for="item in years" :key="item.value" :value="item.value">
              {{ item.label }}
            </option>
          </select>
        </label>
        <form
          class="english-search"
          role="search"
          @submit.prevent="applySearch"
        >
          <Search :size="15" aria-hidden="true" />
          <input
            v-model="search"
            class="input"
            maxlength="60"
            placeholder="搜索卷名或文章标题"
            aria-label="搜索答题组"
            autocomplete="off"
          />
        </form>
        <button v-if="filtering" type="button" class="text-btn" @click="reset">
          重置
        </button>
      </div>
    </div>

    <div v-if="error" class="empty-state" role="alert">
      <span class="empty-mark" aria-hidden="true">!</span>
      <h2 class="empty-title">题库暂时无法加载</h2>
      <p class="empty-copy">{{ error }}</p>
      <button class="btn btn-primary" type="button" @click="load">
        重新加载
      </button>
    </div>
    <div v-else-if="loading" class="english-grid" aria-label="加载中">
      <div
        v-for="n in 6"
        :key="n"
        class="english-card english-card--skeleton"
      ></div>
    </div>
    <div v-else-if="!items.length" class="empty-state">
      <span class="empty-mark" aria-hidden="true">∅</span>
      <h2 class="empty-title">暂无匹配的答题组</h2>
      <p class="empty-copy">换个题型或考试年月试试。</p>
      <button class="btn btn-primary" type="button" @click="reset">
        查看全部
      </button>
    </div>
    <div v-else class="english-grid">
      <RouterLink
        v-for="item in items"
        :key="item.id"
        :to="'/english/' + item.id"
        class="english-card"
        :class="'english-card--' + item.part"
      >
        <div class="english-card-top">
          <span class="english-part">{{ item.kind_name }}</span>
          <span class="english-paper-flag">
            {{ item.level_short }} · {{ dateLabel(item.exam_date) }} · 第{{
              item.paper_no
            }}套
          </span>
        </div>
        <h3 class="english-card-title">{{ item.title }}</h3>
        <p class="english-card-sub">{{ item.paper_title }}</p>
        <div class="english-card-meta">
          <span>{{ item.subtitle }}</span>
          <span>{{ item.question_count }} 题</span>
          <span v-if="item.audio">{{ durationLabel(item) }}</span>
          <span v-if="item.progress" class="english-card-progress">
            {{ scoreLabel(item) }}
          </span>
        </div>
        <span class="english-card-go" aria-hidden="true">→</span>
      </RouterLink>
    </div>
    <Pagination :page="page" :pages="pages" @change="(next) => (page = next)" />
  </section>
</template>
