<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { api, loadMe, state, toast, write } from "../api";

const route = useRoute();
interface InviteStatus {
  code: string;
  confirmed: number;
  pending: number;
  required: number;
  unlocked: boolean;
  bound: boolean;
  download_ready: boolean;
}
const status = ref<InviteStatus>();
const loading = ref(true),
  error = ref(""),
  busy = ref(false);
const inputCode = ref(String(route.query.code || "").slice(0, 10));
const resource = ref<{ url: string; extraction_code: string }>();
const copyFallback = ref("");
const copyInput = ref<HTMLInputElement>();
const inviteUrl = computed(() =>
  status.value
    ? `${location.origin}/invites?code=${encodeURIComponent(status.value.code)}`
    : "",
);
const loginUrl = computed(
  () => `/auth?next=${encodeURIComponent(route.fullPath)}`,
);
const progressWidth = computed(() =>
  status.value
    ? Math.min(
        100,
        Math.round((status.value.confirmed / status.value.required) * 100),
      ) + "%"
    : "0%",
);
let sequence = 0;
async function load() {
  const seq = ++sequence;
  loading.value = true;
  error.value = "";
  status.value = undefined;
  resource.value = undefined;
  copyFallback.value = "";
  try {
    if (!state.sessionReady) await loadMe();
    if (seq !== sequence || !state.user) return;
    const data = await api<InviteStatus>("/me/invites");
    if (seq === sequence) status.value = data;
  } catch (e) {
    if (seq === sequence) error.value = (e as Error).message;
  } finally {
    if (seq === sequence) loading.value = false;
  }
}
watch(() => state.user?.id, load, { immediate: true });
watch(
  () => route.query.code,
  (value) => (inputCode.value = String(value || "").slice(0, 10)),
);
async function bind() {
  if (busy.value) return;
  busy.value = true;
  try {
    await write("/me/invites/bind", {
      code: inputCode.value.trim().toUpperCase(),
    });
    await load();
    toast("邀请人已绑定");
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    busy.value = false;
  }
}
async function copy(value: string) {
  const seq = sequence;
  try {
    await navigator.clipboard.writeText(value);
    toast("已复制");
  } catch {
    if (seq !== sequence) return;
    copyFallback.value = value;
    toast("请长按下方内容复制");
  }
}
async function unlock() {
  const seq = sequence;
  busy.value = true;
  try {
    const data = await api("/me/resources");
    if (seq === sequence) resource.value = data;
  } catch (e) {
    if (seq === sequence) toast((e as Error).message, true);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="page-head">
    <div>
      <h1 class="page-title">邀请与资料</h1>
      <p class="page-sub">邀请 2 位好友并完成验证，即可解锁资料下载。</p>
    </div>
    <div class="head-actions">
      <RouterLink to="/me" class="btn btn-secondary">我的学习</RouterLink>
      <RouterLink to="/" class="btn btn-primary">返回题库</RouterLink>
    </div>
  </div>

  <div v-if="loading" class="loading-panel">加载中…</div>
  <div v-else-if="error" class="empty-state" role="alert">
    <span class="empty-mark" aria-hidden="true">!</span>
    <h2 class="empty-title">邀请信息暂时无法加载</h2>
    <p class="empty-copy">{{ error }}</p>
    <button class="btn btn-primary" @click="load">重试</button>
  </div>
  <div v-else-if="!state.user" class="empty-state">
    <span class="empty-mark" aria-hidden="true">⌁</span>
    <h2 class="empty-title">请先登录</h2>
    <p class="empty-copy">
      登录后查看邀请码、邀请进度与资料权限。
      <template v-if="inputCode">朋友的邀请码：{{ inputCode }}。</template>
    </p>
    <RouterLink :to="loginUrl" class="btn btn-primary">登录 / 注册</RouterLink>
  </div>
  <template v-else-if="status">
    <div class="invite-grid">
      <section class="paper-card">
        <div class="review-toolbar">
          <h2>我的邀请码</h2>
          <span class="tag tag-ghost">10 位 · A–Z / 0–9</span>
        </div>
        <div class="invite-code-box">
          <strong>{{ status.code }}</strong>
          <div class="filter-actions">
            <button
              class="btn btn-secondary btn-sm"
              type="button"
              @click="copy(status.code)"
            >
              复制邀请码
            </button>
            <button
              class="btn btn-ghost btn-sm"
              type="button"
              @click="copy(inviteUrl)"
            >
              复制邀请链接
            </button>
          </div>
        </div>
        <p class="invite-note">
          朋友登录后在本页绑定你的邀请码；每个账号只能绑定一位邀请人，不能更换。
        </p>
        <div>
          <div class="invite-progress-head">
            <span>邀请进度</span>
            <b>{{ status.confirmed }} / {{ status.required }}</b>
          </div>
          <div class="bar-track">
            <span class="bar-fill" :style="{ width: progressWidth }"></span>
          </div>
          <div class="invite-steps">
            <span
              class="invite-step"
              :class="{ 'is-done': status.confirmed >= 1 }"
              >1 · 已确认邀请</span
            >
            <span class="invite-step" :class="{ 'is-done': status.unlocked }"
              >2 · 解锁资料</span
            >
          </div>
          <p class="invite-note">
            待验证邮箱 {{ status.pending }} 人。邀请进度达到
            {{ status.required }} 人后可查看资料。
          </p>
          <button class="text-btn" type="button" :disabled="busy" @click="load">
            刷新进度
          </button>
        </div>
      </section>

      <section class="paper-card">
        <div class="review-toolbar">
          <h2>资料下载</h2>
          <span
            class="tag"
            :class="status.unlocked ? 'tag-cyan' : 'tag-ghost'"
            >{{ status.unlocked ? "已解锁" : "未解锁" }}</span
          >
        </div>
        <div class="resource-box">
          <p>
            {{
              status.unlocked
                ? "资料已解锁，点击下方按钮查看链接与提取码。"
                : `还差 ${Math.max(0, status.required - status.confirmed)} 位确认好友即可解锁资料。`
            }}
          </p>
          <button
            class="btn btn-primary btn-sm"
            type="button"
            :disabled="busy || !status.unlocked || !status.download_ready"
            @click="unlock"
          >
            {{ busy ? "处理中…" : "查看下载链接" }}
          </button>
          <div
            v-if="resource"
            class="download-details"
            style="margin-top: 14px"
          >
            <a
              class="btn btn-secondary btn-sm"
              :href="resource.url"
              target="_blank"
              rel="noopener noreferrer"
              >打开下载链接</a
            >
            <p
              v-if="resource.extraction_code"
              class="text-source-note"
              style="margin: 0"
            >
              提取码：<strong>{{ resource.extraction_code }}</strong>
              <button
                class="text-btn"
                type="button"
                @click="copy(resource.extraction_code)"
              >
                复制
              </button>
            </p>
            <button class="text-btn" type="button" @click="copy(resource.url)">
              复制下载链接
            </button>
          </div>
        </div>
        <p v-if="status.unlocked && !status.download_ready" class="invite-note">
          管理员正在准备资料下载，稍后再来查看。
        </p>
        <p v-if="state.health.mode === 'supabase'" class="invite-note">
          好友验证邮箱并绑定邀请码后计入进度，未更新时请刷新。
        </p>
        <p class="invite-note">复制失败时会展开只读输入框，可长按选择。</p>
      </section>

      <section class="paper-card">
        <div class="review-toolbar">
          <h2>绑定邀请人</h2>
          <span class="tag tag-ghost">每个账号一次</span>
        </div>
        <p v-if="status.bound" class="answer-lock-note">
          已绑定邀请人，每个账号只能绑定一次。
        </p>
        <form v-else class="ai-key-form" @submit.prevent="bind">
          <label class="field"
            >朋友的邀请码<input
              v-model.trim="inputCode"
              class="input"
              maxlength="10"
              minlength="10"
              autocomplete="off"
              autocapitalize="characters"
              required
              :disabled="busy"
          /></label>
          <p class="text-source-note" style="margin: 0">
            绑定后不能更换，请确认邀请码来自邀请你的朋友。
          </p>
          <div class="ai-key-actions">
            <button class="btn btn-secondary" :disabled="busy">确认绑定</button>
          </div>
        </form>
      </section>
    </div>

    <label v-if="copyFallback" class="field" style="margin-top: 18px">
      长按复制
      <input
        ref="copyInput"
        class="input"
        :value="copyFallback"
        readonly
        @focus="copyInput?.select()"
      />
    </label>
  </template>
</template>
