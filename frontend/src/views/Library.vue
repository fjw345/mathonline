<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { ArrowRight, Search } from "lucide-vue-next";
import { api, typeName } from "../api";
import type { KnowledgeFilterOption, Problem } from "../types";
import ProblemCard from "../components/ProblemCard.vue";
import Pagination from "../components/Pagination.vue";

const router = useRouter();
const catalog = ref({
  total: 0,
  years: [] as number[],
  tags: [] as string[],
  knowledge: [] as KnowledgeFilterOption[],
});
const items = ref<Problem[]>([]);
const total = ref(0);
const loading = ref(true);
const error = ref("");
const page = ref(1);
const tag = ref("");
const knowledge = ref("");
const year = ref("");
const type = ref("");
const search = ref("");
const knowledgeGroups = computed(() => {
  const groups: { domain: string; items: KnowledgeFilterOption[] }[] = [];
  for (const item of catalog.value.knowledge) {
    if (!item.count) continue;
    const group = groups.find((entry) => entry.domain === item.domain);
    if (group) group.items.push(item);
    else groups.push({ domain: item.domain, items: [item] });
  }
  return groups;
});
const pages = computed(() => Math.max(1, Math.ceil(total.value / 12)));
const filtering = computed(
  () =>
    !!(
      tag.value ||
      knowledge.value ||
      year.value ||
      type.value ||
      search.value
    ),
);
let requestId = 0;
let controller: AbortController | undefined;
function params() {
  const p = new URLSearchParams({ page: String(page.value) });
  if (year.value) p.set("year", year.value);
  if (type.value) p.set("type", type.value);
  if (search.value) p.set("q", search.value);
  if (tag.value) p.set("tag", tag.value);
  if (knowledge.value) p.set("knowledge", knowledge.value);
  return p;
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
    const data = await api("/problems?" + params(), { signal });
    if (id === requestId) {
      items.value = data.items;
      total.value = data.total;
    }
  } catch (e) {
    if (id === requestId) error.value = (e as Error).message;
  } finally {
    if (id === requestId) loading.value = false;
  }
}
onMounted(async () => {
  const initialLoad = load();
  try {
    catalog.value = await api("/catalog");
  } catch (e) {
    error.value = (e as Error).message;
  }
  await initialLoad;
});
watch([year, type, tag, knowledge], () => {
  if (page.value !== 1) page.value = 1;
  else void load();
});
watch(page, load);
function doSearch() {
  if (page.value !== 1) page.value = 1;
  else void load();
}
function reset() {
  const needsLoad =
    !tag.value &&
    !knowledge.value &&
    !year.value &&
    !type.value &&
    page.value === 1;
  tag.value = "";
  knowledge.value = "";
  year.value = "";
  type.value = "";
  search.value = "";
  page.value = 1;
  if (needsLoad) void load();
}
onBeforeUnmount(() => {
  requestId++;
  controller?.abort();
});
function random() {
  const p = params();
  p.delete("page");
  router.push("/practice?" + p);
}
function dailyRoute() {
  const p = params();
  p.delete("page");
  const query = p.toString();
  return "/daily" + (query ? "?" + query : "");
}
function pageChange(next: number) {
  page.value = next;
}
</script>

<template>
  <section class="library-hero">
    <div class="hero-copy">
      <h1 class="hero-title">别样的数学<br /><em>♂练习大战</em></h1>
      <p class="hero-lead">按知识点、年份和题型筛题，或直接随机练一道。</p>
      <div class="hero-actions">
        <RouterLink :to="dailyRoute()" class="btn btn-primary"
          >每日一题 <ArrowRight :size="16" /></RouterLink
        ><button class="btn btn-secondary" type="button" @click="random">
          随机练习</button
        ><RouterLink to="/mock" class="btn btn-ghost">考试预测</RouterLink>
      </div>
    </div>
    <aside class="hero-panel" aria-label="今日训练入口">
      <div class="hero-panel-head"><span class="eyebrow">今日训练</span></div>
      <RouterLink class="hero-task" :to="dailyRoute()">
        <span class="hero-task-body">
          <strong>每日一题</strong>
          <small>当天固定一道，完成核对后打卡</small>
        </span>
        <span class="hero-task-go" aria-hidden="true">→</span>
      </RouterLink>
      <button class="hero-task" type="button" @click="random">
        <span class="hero-task-body">
          <strong>随机练习</strong>
          <small>按当前筛选抽题，草稿自动保留</small>
        </span>
        <span class="hero-task-go" aria-hidden="true">→</span>
      </button>
      <RouterLink class="hero-task" to="/mock">
        <span class="hero-task-body">
          <strong>考试预测</strong>
          <small>按往年结构组一张可作答的模拟卷</small>
        </span>
        <span class="hero-task-go" aria-hidden="true">→</span>
      </RouterLink>
    </aside>
  </section>

  <section class="library-section" aria-labelledby="bankTitle">
    <div class="section-heading">
      <h2 id="bankTitle">
        题库 <span class="count">{{ catalog.total }}</span>
      </h2>
      <p>历史北交期末 / CMC 非数 / 考研数学真题集合</p>
    </div>

    <form class="filter-grid" role="search" @submit.prevent="doSearch">
      <label class="field">
        知识点
        <select v-model="knowledge" class="select" aria-label="知识点">
          <option value="">全部知识点</option>
          <optgroup
            v-for="group in knowledgeGroups"
            :key="group.domain"
            :label="group.domain"
          >
            <option
              v-for="item in group.items"
              :key="item.code"
              :value="item.code"
            >
              {{ item.name }}（{{ item.count }}）
            </option>
          </optgroup>
        </select>
      </label>
      <label class="field">
        标签
        <select v-model="tag" class="select" aria-label="标签">
          <option value="">全部标签</option>
          <option v-for="value in catalog.tags" :key="value" :value="value">
            {{ value }}
          </option>
        </select>
      </label>
      <label class="field">
        年份
        <select v-model="year" class="select" aria-label="年份">
          <option value="">全部年份</option>
          <option v-for="y in catalog.years" :key="y" :value="String(y)">
            {{ y }} 年
          </option>
        </select>
      </label>
      <label class="field">
        题型
        <select v-model="type" class="select" aria-label="题型">
          <option value="">全部题型</option>
          <option
            v-for="t in ['blank', 'solution', 'choice']"
            :key="t"
            :value="t"
          >
            {{ typeName(t) }}
          </option>
        </select>
      </label>
      <label class="field">
        关键词
        <span class="search-field">
          <Search :size="16" />
          <input
            v-model="search"
            class="input"
            maxlength="200"
            placeholder="标题、题号、标签或题面"
            autocomplete="off"
          />
        </span>
      </label>
      <div class="filter-actions">
        <button type="submit" class="btn btn-primary">应用筛选</button>
        <button type="button" class="btn btn-secondary" @click="reset">
          重置
        </button>
      </div>
    </form>

    <div class="results-caption">
      <span
        >共 {{ total }} 道题<template v-if="filtering"> · 已筛选</template
        ><template v-else> · 填空题与解答题提交后需核对</template></span
      >
      <div class="results-actions">
        <button v-if="filtering" type="button" @click="reset">清空筛选</button>
        <RouterLink :to="dailyRoute()" class="text-btn">每日一题</RouterLink>
        <button type="button" class="text-btn" @click="random">随机练习</button>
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
    <div v-else-if="loading" class="card-grid" aria-label="加载题库中">
      <div v-for="n in 6" :key="n" class="skeleton-card"></div>
    </div>
    <div v-else-if="!items.length" class="empty-state">
      <span class="empty-mark" aria-hidden="true">∅</span>
      <h2 class="empty-title">暂无匹配题目</h2>
      <p class="empty-copy">换个知识点或关键词试试。</p>
      <button class="btn btn-primary" type="button" @click="reset">
        查看全部题目
      </button>
    </div>
    <div v-else class="card-grid">
      <ProblemCard v-for="p in items" :key="p.id" :problem="p" />
    </div>
    <Pagination :page="page" :pages="pages" @change="pageChange" />
  </section>
</template>
