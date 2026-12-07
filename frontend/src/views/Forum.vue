<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowRight } from "lucide-vue-next";
import { api, typeName } from "../api";
import type { ForumPost } from "../types";
import ImageGallery from "../components/ImageGallery.vue";
import Pagination from "../components/Pagination.vue";

const route = useRoute(),
  router = useRouter();
const items = ref<ForumPost[]>([]),
  total = ref(0),
  loading = ref(true),
  error = ref("");
const expanded = ref(new Set<string>());
const page = computed(() => {
  const n = Number(route.query.page || 1);
  return Number.isSafeInteger(n) && n > 0 ? n : 1;
});
const pages = computed(() => Math.max(1, Math.ceil(total.value / 12)));
const dates = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});
const dateLabel = (value: string) => dates.format(new Date(value));
const hasLongBody = (body: string) =>
  body.length > 240 || body.split("\n").length > 6;
const target = (s: ForumPost) => ({
  path: "/problems/" + s.problem.id,
  query: { solution: s.id },
});
let sequence = 0;
onBeforeUnmount(() => ++sequence);
async function load() {
  const seq = ++sequence;
  loading.value = true;
  error.value = "";
  expanded.value.clear();
  try {
    const data = await api<{ items: ForumPost[]; total: number }>(
      "/forum?page=" + page.value,
    );
    if (seq !== sequence) return;
    items.value = data.items;
    total.value = data.total;
    if (page.value > pages.value) {
      await router.replace({
        path: "/forum",
        query: pages.value > 1 ? { page: pages.value } : {},
      });
    }
  } catch (e) {
    if (seq === sequence) error.value = (e as Error).message;
  } finally {
    if (seq === sequence) loading.value = false;
  }
}
watch(page, load, { immediate: true });
function turn(n: number) {
  router.push({ path: "/forum", query: n > 1 ? { page: n } : {} });
}
</script>

<template>
  <div class="page-head">
    <div>
      <h1 class="page-title">论坛</h1>
    </div>
    <div class="head-actions">
      <RouterLink to="/" class="btn btn-secondary">去题库</RouterLink>
      <RouterLink to="/practice" class="btn btn-primary"
        >随机练习 <ArrowRight :size="16"
      /></RouterLink>
    </div>
  </div>

  <div v-if="loading" class="loading-panel" role="status">加载中…</div>
  <div v-else-if="error" class="empty-state" role="alert">
    <span class="empty-mark" aria-hidden="true">!</span>
    <h2 class="empty-title">论坛暂时无法加载</h2>
    <p class="empty-copy">{{ error }}</p>
    <button class="btn btn-primary" @click="load">重试</button>
  </div>
  <template v-else>
    <div class="forum-summary">
      <span>共 {{ total }} 篇已发布题解</span>
      <span>按发布时间倒序 · 12 条 / 页</span>
    </div>
    <div v-if="!items.length" class="empty-state" style="margin-top: 20px">
      <span class="empty-mark" aria-hidden="true">∅</span>
      <h2 class="empty-title">暂无已发布题解</h2>
      <p class="empty-copy">做对题目后可分享题解，审核通过后展示在这里。</p>
      <RouterLink to="/" class="btn btn-primary"
        >去做题 <ArrowRight :size="16"
      /></RouterLink>
    </div>
    <article v-for="s in items" :key="s.id" class="forum-post">
      <div class="forum-post-head">
        <span class="avatar avatar-sm" aria-hidden="true">
          <img v-if="s.author_avatar_url" :src="s.author_avatar_url" alt="" />
          <template v-else>{{ s.author.slice(0, 1) }}</template>
        </span>
        <span class="forum-author">{{ s.author }}</span>
        <time class="forum-date" :datetime="s.created_at">{{
          dateLabel(s.created_at)
        }}</time>
      </div>
      <h2>
        <RouterLink :to="target(s)">{{ s.problem.title }}</RouterLink>
      </h2>
      <div class="forum-tags">
        <span class="tag tag-ghost">{{ typeName(s.problem.type) }}</span>
        <span>{{ s.problem.year }} 年</span>
        <span v-for="tag in s.problem.tags" :key="tag">#{{ tag }}</span>
      </div>
      <p
        v-if="s.body"
        class="forum-body preserve-text"
        :class="{
          'body-preview': hasLongBody(s.body) && !expanded.has(s.id),
        }"
      >
        {{
          expanded.has(s.id) || !hasLongBody(s.body)
            ? s.body
            : s.body.slice(0, 240) + "…"
        }}
      </p>
      <button
        v-if="hasLongBody(s.body)"
        class="text-btn"
        type="button"
        :aria-expanded="expanded.has(s.id)"
        @click="expanded.has(s.id) ? expanded.delete(s.id) : expanded.add(s.id)"
      >
        {{ expanded.has(s.id) ? "收起全文" : "展开全文" }}
      </button>
      <ImageGallery
        v-if="s.images.length"
        :images="s.images"
        label="题解"
        compact
      />
      <div class="forum-post-footer">
        <span>题解</span>
        <RouterLink :to="target(s)" class="btn btn-secondary btn-sm"
          >查看与讨论 <ArrowRight :size="15"
        /></RouterLink>
      </div>
    </article>
    <Pagination :page="page" :pages="pages" @change="turn" />
  </template>
</template>
