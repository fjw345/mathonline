<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import {
  ArrowRight,
  ClipboardList,
  RefreshCw,
  Sparkles,
  Trash2,
} from "lucide-vue-next";
import { api, loadMe, state, toast, typeName } from "../api";
import type {
  MockPaper,
  MockPaperSummary,
  MockSubject,
  MockSubjectsResponse,
} from "../types";
import { askConfirm } from "../ui";

const router = useRouter();
const subjects = ref<MockSubject[]>([]);
const papers = ref<MockPaperSummary[]>([]);
const aiReady = ref(false);
const aiKeyReady = ref(false);
const loading = ref(true);
const creating = ref("");
const error = ref("");
const difficulty = ref("standard");
const difficulties = [
  { value: "standard", label: "standard · 接近往年" },
  { value: "easier", label: "easier · 偏基础" },
  { value: "harder", label: "harder · 偏综合" },
];
function yearsLabel(item: MockSubject) {
  if (!item.years.length) return "暂无年份";
  const newest = item.years[0];
  const oldest = item.years[item.years.length - 1];
  return (newest === oldest ? String(newest) : `${oldest}–${newest}`) + " 年";
}
function typeMix(item: MockSubject) {
  return ["choice", "blank", "solution"]
    .map((kind) => `${typeName(kind)} ${item.type_mix[kind] || 0}`)
    .join(" · ");
}
async function load() {
  loading.value = true;
  error.value = "";
  try {
    if (!state.sessionReady) await loadMe();
    const [catalog, mine] = await Promise.all([
      api<MockSubjectsResponse>("/mock/subjects"),
      state.user
        ? api<{ items: MockPaperSummary[] }>("/mock/papers")
        : Promise.resolve({ items: [] }),
    ]);
    subjects.value = catalog.subjects;
    aiReady.value = catalog.ai;
    aiKeyReady.value = catalog.ai_key;
    papers.value = mine.items;
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}
onMounted(load);
async function create(subject: string) {
  if (!state.user) {
    router.push("/auth?next=/mock");
    return;
  }
  if (!aiReady.value) {
    toast("AI 生题未配置，暂时无法组卷。", true);
    return;
  }
  if (!aiKeyReady.value) {
    toast("请先在「我的学习 → AI 设置」配置 DeepSeek API 密钥。", true);
    router.push("/me?tab=ai");
    return;
  }
  creating.value = subject;
  try {
    const paper = await api<MockPaper>("/mock/papers", {
      method: "POST",
      body: JSON.stringify({ subject, difficulty: difficulty.value }),
      signal: AbortSignal.timeout(360000),
    });
    await router.push("/mock/" + paper.id);
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    creating.value = "";
  }
}
async function remove(paper: MockPaperSummary) {
  const ok = await askConfirm({
    title: "删除这张模拟卷？",
    body: "已交卷的解析与自评结果会一起删除，无法恢复。",
    confirmLabel: "删除",
    danger: true,
  });
  if (!ok) return;
  try {
    await api("/mock/papers/" + encodeURIComponent(paper.id), {
      method: "DELETE",
    });
    papers.value = papers.value.filter((item) => item.id !== paper.id);
    toast("模拟卷已删除");
  } catch (e) {
    toast((e as Error).message, true);
  }
}
function scoreText(paper: MockPaperSummary) {
  return paper.status === "submitted"
    ? `${paper.score} / ${paper.max_score}`
    : "—";
}
</script>

<template>
  <div class="page-head">
    <div>
      <h1 class="page-title">考试预测</h1>
      <p class="page-sub">
        按往年卷的知识点分布、题型与难度预测下一张卷，生成可在线作答的模拟卷。
      </p>
    </div>
    <div class="head-actions">
      <RouterLink to="/me?tab=analysis" class="btn btn-secondary"
        >学情分析</RouterLink
      >
      <RouterLink to="/" class="btn btn-ghost">返回题库</RouterLink>
    </div>
  </div>

  <section class="paper-card mock-note">
    <h2><Sparkles :size="20" /> 预测怎么来的</h2>
    <p>
      先统计每科近 6 年的题型结构、知识点权重与难度，再由模型给出预测蓝图；
      题目优先从现有题库按知识点挑选，每张卷至少包含一道 AI
      仿题（同思路、换数据，并经独立求解校验），因此每张卷都有一道新题可练。
    </p>
    <p v-if="!aiReady" class="form-warning" style="margin-top: 10px">
      当前环境未配置 AI 生题，暂时只能浏览预测分析，无法生成模拟卷。
    </p>
    <p
      v-else-if="state.user && !aiKeyReady"
      class="form-warning"
      style="margin-top: 10px"
    >
      还没有配置 DeepSeek API 密钥。先到
      <RouterLink to="/me?tab=ai" class="text-btn"
        >我的学习 → AI 设置</RouterLink
      >
      保存自己的密钥，再回来生成模拟卷。
    </p>
  </section>

  <div v-if="loading" class="loading-panel">加载中…</div>
  <div v-else-if="error" class="empty-state" role="alert">
    <span class="empty-mark" aria-hidden="true">!</span>
    <h2 class="empty-title">考试预测暂时无法加载</h2>
    <p class="empty-copy">{{ error }}</p>
    <button class="btn btn-primary" @click="load">重试</button>
  </div>
  <template v-else>
    <div class="mock-toolbar">
      <h2>选择科目</h2>
      <label class="field" style="min-width: 200px">
        难度
        <select v-model="difficulty" class="select" aria-label="难度">
          <option
            v-for="item in difficulties"
            :key="item.value"
            :value="item.value"
          >
            {{ item.label }}
          </option>
        </select>
      </label>
    </div>

    <div v-if="!subjects.length" class="empty-state">
      <span class="empty-mark" aria-hidden="true"
        ><ClipboardList :size="20"
      /></span>
      <h2 class="empty-title">暂无可预测的科目</h2>
      <p class="empty-copy">需要先完成题库导入与知识点标注。</p>
    </div>
    <div v-else class="subject-grid">
      <article
        v-for="item in subjects"
        :key="item.subject"
        class="paper-card subject-card"
      >
        <div class="subject-meta">
          <span>{{ yearsLabel(item) }}</span>
          <span>{{ item.problems }} 道往年题</span>
          <span>{{ typeMix(item) }}</span>
        </div>
        <h3>{{ item.subject }}</h3>
        <div class="knowledge-row">
          <span
            v-for="point in item.knowledge.slice(0, 4)"
            :key="point.code"
            class="knowledge-chip"
            >{{ point.name }}</span
          >
        </div>
        <p
          v-if="item.difficulty.sample"
          class="text-source-note"
          style="margin: 0"
        >
          平均内部难度 {{ item.difficulty.mean }} / 5
        </p>
        <button
          class="btn btn-secondary btn-block"
          type="button"
          :disabled="!item.ready || !aiReady || !!creating"
          @click="create(item.subject)"
        >
          <Sparkles :size="15" />
          {{
            creating === item.subject
              ? "预测与组卷中…"
              : item.ready
                ? "生成模拟卷"
                : "题量不足"
          }}
        </button>
        <p
          v-if="creating === item.subject"
          class="text-source-note"
          style="margin: 0"
        >
          通常 10–30 秒；使用强推理模型时可能要 1–3 分钟：分析 → 组卷 → AI 生题
          → 校验可解性。
        </p>
      </article>
    </div>

    <section class="my-papers" aria-labelledby="myPapersTitle">
      <div class="mock-toolbar">
        <h2 id="myPapersTitle">我的模拟卷</h2>
        <button
          class="text-btn"
          type="button"
          :disabled="loading"
          @click="load"
        >
          <RefreshCw :size="15" />刷新
        </button>
      </div>
      <div v-if="!papers.length" class="community-empty">
        还没有模拟卷。选一个科目生成第一张卷。
      </div>
      <div v-else class="paper-list">
        <article v-for="paper in papers" :key="paper.id" class="paper-row">
          <div>
            <h3>
              <RouterLink :to="'/mock/' + paper.id">{{
                paper.title
              }}</RouterLink>
            </h3>
            <p class="muted">
              {{ paper.subject }} · {{ paper.duration_minutes }} 分钟 ·
              {{ paper.ai_items }} 道 AI 仿题 ·
              {{ (paper.submitted_at || paper.created_at).slice(0, 10) }}
            </p>
          </div>
          <div class="muted">
            {{ paper.status === "submitted" ? "已交卷" : "未交卷" }}
          </div>
          <div class="score-chip">
            {{ scoreText(paper) }}
            <small v-if="paper.status === 'submitted'" style="font-size: 12px"
              >分</small
            >
          </div>
          <div class="row-actions">
            <RouterLink
              :to="'/mock/' + paper.id"
              class="btn btn-secondary btn-sm"
            >
              {{ paper.status === "submitted" ? "查看解析" : "继续作答" }}
              <ArrowRight :size="14" />
            </RouterLink>
            <button
              class="icon-btn"
              type="button"
              aria-label="删除模拟卷"
              @click="remove(paper)"
            >
              <Trash2 :size="15" />
            </button>
          </div>
        </article>
      </div>
    </section>
  </template>
</template>
