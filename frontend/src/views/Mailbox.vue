<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, loadMe, state, toast, write } from "../api";
import type { Announcement } from "../types";
import Pagination from "../components/Pagination.vue";

const rows = ref<Announcement[]>([]);
const opened = ref("");
const page = ref(1),
  total = ref(0),
  loading = ref(true),
  error = ref("");
const pages = computed(() => Math.max(1, Math.ceil(total.value / 12)));
let sequence = 0;
async function load() {
  const seq = ++sequence;
  loading.value = true;
  error.value = "";
  rows.value = [];
  opened.value = "";
  try {
    if (!state.sessionReady) await loadMe();
    if (seq !== sequence || !state.user) return;
    const data = await api(`/mailbox?page=${page.value}`);
    if (seq !== sequence) return;
    rows.value = data.items;
    total.value = data.total;
  } catch (e) {
    if (seq === sequence) error.value = (e as Error).message;
  } finally {
    if (seq === sequence) loading.value = false;
  }
}
watch([page, () => state.user?.id], load, { immediate: true });
async function open(row: Announcement) {
  if (opened.value === row.id) {
    opened.value = "";
    return;
  }
  opened.value = row.id;
  if (!row.is_read) {
    try {
      await write(`/mailbox/${row.id}/read`, { revision: row.revision }, "PUT");
      row.is_read = true;
    } catch (e) {
      toast((e as Error).message, true);
    }
  }
}
function date(value: string) {
  return new Date(value).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai" });
}
function turn(next: number) {
  page.value = next;
}
</script>

<template>
  <div class="page-head">
    <div>
      <h1 class="page-title">更新信箱</h1>
      <p class="page-sub">平台更新、规则变更与维护记录。</p>
    </div>
    <div class="head-actions">
      <RouterLink to="/" class="btn btn-secondary">返回题库</RouterLink>
      <RouterLink
        v-if="state.user?.role === 'admin'"
        to="/admin?tab=announcements"
        class="btn btn-primary"
        >发布更新</RouterLink
      >
    </div>
  </div>

  <div v-if="loading" class="loading-panel">加载中…</div>
  <div v-else-if="error" class="empty-state" role="alert">
    <span class="empty-mark" aria-hidden="true">!</span>
    <h2 class="empty-title">信箱暂时无法加载</h2>
    <p class="empty-copy">{{ error }}</p>
    <button class="btn btn-primary" @click="load">重试</button>
  </div>
  <div v-else-if="!state.user" class="empty-state">
    <span class="empty-mark" aria-hidden="true">⌁</span>
    <h2 class="empty-title">请先登录</h2>
    <p class="empty-copy">登录后查看公告并记录已读状态。</p>
    <RouterLink class="btn btn-primary" to="/auth?next=/mailbox"
      >登录 / 注册</RouterLink
    >
  </div>
  <template v-else>
    <div v-if="!rows.length" class="empty-state">
      <span class="empty-mark" aria-hidden="true">∅</span>
      <h2 class="empty-title">暂无更新</h2>
      <p class="empty-copy">管理员发布公告后会出现在这里。</p>
    </div>
    <div v-else class="mail-list">
      <article v-for="row in rows" :key="row.id" class="mail-item">
        <button
          class="mail-title"
          type="button"
          :aria-expanded="opened === row.id"
          :aria-controls="`mail-${row.id}`"
          @click="open(row)"
        >
          <strong>{{ row.title }}</strong>
          <span class="tag" :class="row.is_read ? 'tag-ghost' : 'tag-signal'">{{
            row.is_read ? "已读" : "未读"
          }}</span>
          <span v-if="row.revision > 1" class="tag tag-cyan">已更新</span>
          <span class="mono-label">{{ date(row.created_at) }}</span>
        </button>
        <p class="mail-meta">
          版本 r{{ row.revision }} ·
          {{
            row.revision > 1
              ? "内容有更新，已读状态按新版本重新计算"
              : "发布后未改版"
          }}
        </p>
        <p v-if="opened === row.id" :id="`mail-${row.id}`" class="mail-body">
          {{ row.body }}
        </p>
      </article>
    </div>
    <Pagination :page="page" :pages="pages" @change="turn" />
  </template>
</template>
