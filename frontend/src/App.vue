<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  BookOpen,
  CalendarCheck,
  Dices,
  Flame,
  Target,
  MessagesSquare,
  GraduationCap,
  SlidersHorizontal,
  Mail,
  UserPlus,
  LogIn,
  LogOut,
  Menu,
  X,
  ArrowRight,
  Languages,
  Sun,
  Moon,
} from "lucide-vue-next";
import { api, loadMe, state, toast } from "./api";
import { rememberedPracticeRoute } from "./practiceFilters";
import { theme, toggleTheme } from "./theme";
import { askConfirm } from "./ui";
import PageBoundary from "./components/PageBoundary.vue";
import ConfirmDialog from "./components/ConfirmDialog.vue";

const router = useRouter();
const route = useRoute();

const nav = [
  { path: "/", label: "题库", short: "题库", icon: BookOpen, key: "library" },
  {
    path: "/english",
    label: "英语四六级",
    short: "英语",
    icon: Languages,
    key: "english",
  },
  {
    path: "/daily",
    label: "每日一题",
    short: "每日",
    icon: CalendarCheck,
    key: "daily",
  },
  {
    path: "/practice",
    label: "随机练习",
    short: "练习",
    icon: Dices,
    key: "practice",
  },
  {
    path: "/mock",
    label: "考试预测",
    short: "预测",
    icon: Target,
    key: "mock",
  },
  {
    path: "/survival",
    label: "生存模式",
    short: "生存",
    icon: Flame,
    key: "survival",
  },
  {
    path: "/forum",
    label: "论坛",
    short: "论坛",
    icon: MessagesSquare,
    key: "forum",
  },
  {
    path: "/me",
    label: "我的学习",
    short: "我的",
    icon: GraduationCap,
    key: "me",
  },
];

const pageKey = computed(() => {
  const path = route.path;
  if (path === "/") return "library";
  if (path.startsWith("/problems/")) return "problem";
  if (path === "/english") return "english";
  if (path.startsWith("/english/")) return "english-section";
  if (path === "/practice") return "practice";
  if (path === "/daily") return "daily";
  if (path === "/mock") return "mock";
  if (path.startsWith("/mock/")) return "mock-paper";
  if (path === "/survival") return "survival";
  if (path.startsWith("/survival/")) return "survival-run";
  if (path === "/forum") return "forum";
  if (path === "/me") return "me";
  if (path === "/mailbox") return "mailbox";
  if (path === "/invites") return "invites";
  if (path === "/admin") return "admin";
  if (path === "/auth") return "auth";
  return "library";
});

const pageClass = computed(() => {
  const key = pageKey.value;
  if (key === "problem" || key === "practice" || key === "daily")
    return "problem-page";
  if (key === "english-section") return "problem-page english-section-page";
  if (key === "english") return "english-page";
  if (key === "mock-paper") return "problem-page mock-paper-page";
  if (key === "survival-run") return "problem-page survival-run-page";
  return key + "-page";
});

const isAuth = computed(() => route.path === "/auth");

function active(key: string) {
  const path = route.path;
  if (key === "library") return path === "/";
  if (key === "english")
    return path === "/english" || path.startsWith("/english/");
  if (key === "mock") return path === "/mock" || path.startsWith("/mock/");
  if (key === "survival")
    return path === "/survival" || path.startsWith("/survival/");
  return path === "/" + key;
}

const practiceRoute = computed(() => rememberedPracticeRoute(state.user?.id));

const initial = computed(() => state.user?.nickname?.slice(0, 1) || "同");

const todayLabel = computed(() => {
  const raw = state.health.date;
  const date = raw ? new Date(raw + "T00:00:00+08:00") : new Date();
  if (Number.isNaN(date.getTime())) return "";
  const week = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}.${pad(date.getMonth() + 1)}.${pad(
    date.getDate(),
  )} ${week[date.getDay()]}`;
});

const year = new Date().getFullYear();
const menu = ref<HTMLDialogElement>();

onMounted(async () => {
  try {
    state.health = await api("/health");
    await loadMe();
  } catch (e) {
    toast((e as Error).message, true);
  }
  window.addEventListener("scroll", progress, { passive: true });
  progress();
});

onBeforeUnmount(() => {
  window.removeEventListener("scroll", progress);
  delete document.body.dataset.page;
});

function progress() {
  const max = document.documentElement.scrollHeight - window.innerHeight;
  const value = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0;
  document.documentElement.style.setProperty(
    "--scroll-progress",
    String(value),
  );
}

watch(
  pageKey,
  (key) => {
    document.body.dataset.page = key;
  },
  { immediate: true },
);

function openMenu() {
  menu.value?.showModal();
}

function closeMenu() {
  menu.value?.close();
}

async function logout() {
  const ok = await askConfirm({
    title: "退出登录？",
    body: "学习记录、草稿和错题仍保存在服务器。下次登录后可以继续。",
    confirmLabel: "退出登录",
    danger: true,
  });
  if (!ok) return;
  try {
    await api("/auth/logout", { method: "POST" });
    state.user = null;
    await router.push("/");
    toast("已退出登录");
  } catch (e) {
    toast((e as Error).message, true);
  }
}

function closeOnBackdrop(event: MouseEvent) {
  if (event.target === menu.value) closeMenu();
}
</script>

<template>
  <a class="skip-link" href="#main">跳到主要内容</a>
  <template v-if="isAuth">
    <main id="main" class="auth-shell">
      <button
        class="icon-btn theme-toggle auth-theme-toggle"
        type="button"
        :title="theme === 'dark' ? '切换到浅色主题' : '切换到深色主题'"
        :aria-label="theme === 'dark' ? '切换到浅色主题' : '切换到深色主题'"
        @click="toggleTheme"
      >
        <Sun v-if="theme === 'dark'" :size="17" />
        <Moon v-else :size="17" />
      </button>
      <PageBoundary><RouterView /></PageBoundary>
    </main>
  </template>
  <div v-else class="app-shell">
    <aside class="rail" aria-label="站点导航">
      <div class="rail-brand">
        <RouterLink to="/" class="brand" aria-label="嗟，来算 题库首页">
          <img
            class="brand-mark"
            src="/favicon.svg"
            alt=""
            aria-hidden="true"
          />
          <span class="brand-word">嗟，来算</span>
        </RouterLink>
      </div>
      <nav class="rail-nav" aria-label="主导航">
        <RouterLink
          v-for="item in nav"
          :key="item.key"
          :to="item.path === '/practice' ? practiceRoute : item.path"
          class="nav-link"
          :class="{ 'is-active': active(item.key) }"
          :aria-current="active(item.key) ? 'page' : undefined"
        >
          <span class="nav-icon" aria-hidden="true"
            ><component :is="item.icon" :size="18"
          /></span>
          <span class="nav-label">
            <span class="nav-label-full">{{ item.label }}</span>
            <span class="nav-label-short">{{ item.short }}</span>
          </span>
          <b
            v-if="item.key === 'me' && state.stats.mistakes"
            class="count-badge"
            :title="`${state.stats.mistakes} 道待复习错题`"
            >{{ state.stats.mistakes }}</b
          >
        </RouterLink>
        <RouterLink
          v-if="state.user && state.user.role !== 'user'"
          to="/admin"
          class="nav-link nav-link--admin"
          :class="{ 'is-active': route.path === '/admin' }"
          :aria-current="route.path === '/admin' ? 'page' : undefined"
        >
          <span class="nav-icon" aria-hidden="true"
            ><SlidersHorizontal :size="18"
          /></span>
          <span class="nav-label">
            <span class="nav-label-full">管理</span>
            <span class="nav-label-short">管理</span>
          </span>
        </RouterLink>
      </nav>
      <div class="rail-secondary">
        <RouterLink to="/mailbox" title="更新信箱">
          <span class="nav-icon" aria-hidden="true"><Mail :size="17" /></span>
          <span class="tool-label">更新信箱</span>
        </RouterLink>
        <RouterLink to="/invites" title="邀请与资料">
          <span class="nav-icon" aria-hidden="true"
            ><UserPlus :size="17"
          /></span>
          <span class="tool-label">邀请与资料</span>
        </RouterLink>
      </div>
      <div class="rail-foot">
        <div v-if="state.user" class="streak">
          <span class="streak-num">{{ state.stats.checkins }}</span>
          <span class="streak-label">天累计打卡</span>
        </div>
        <div v-if="state.user" class="rail-user-wrap">
          <RouterLink to="/me" class="rail-user" aria-label="打开我的学习">
            <span class="avatar">
              <img
                v-if="state.user.avatar_url"
                :src="state.user.avatar_url"
                alt=""
              />
              <template v-else>{{ initial }}</template>
            </span>
            <span class="rail-user-main">
              <strong>{{ state.user.nickname }}</strong>
            </span>
            <span class="rail-user-arrow" aria-hidden="true">→</span>
          </RouterLink>
          <button
            class="rail-logout"
            type="button"
            title="退出登录"
            aria-label="退出登录"
            @click="logout"
          >
            <LogOut :size="16" />
            <span class="rail-logout-label">退出</span>
          </button>
        </div>
        <RouterLink v-else to="/auth" class="rail-login">
          <LogIn :size="16" />
          <span class="rail-login-label">登录 / 注册</span>
        </RouterLink>
      </div>
    </aside>
    <div class="main">
      <header class="topbar">
        <div class="topbar-left">
          <span class="topbar-title">别样的数学练习大战</span>
        </div>
        <div class="topbar-right">
          <span v-if="todayLabel" class="topbar-date">{{ todayLabel }}</span>
          <button
            class="icon-btn theme-toggle"
            type="button"
            :title="theme === 'dark' ? '切换到浅色主题' : '切换到深色主题'"
            :aria-label="theme === 'dark' ? '切换到浅色主题' : '切换到深色主题'"
            @click="toggleTheme"
          >
            <Sun v-if="theme === 'dark'" :size="17" />
            <Moon v-else :size="17" />
          </button>
          <button
            class="icon-btn mobile-menu-btn"
            type="button"
            aria-label="打开全部导航"
            @click="openMenu"
          >
            <Menu :size="18" />
          </button>
          <RouterLink
            v-if="state.user"
            to="/me"
            class="avatar avatar-sm"
            aria-label="打开我的学习"
          >
            <img
              v-if="state.user.avatar_url"
              :src="state.user.avatar_url"
              alt=""
            />
            <template v-else>{{ initial }}</template>
          </RouterLink>
          <RouterLink v-else to="/auth" class="btn btn-secondary btn-sm"
            >登录</RouterLink
          >
        </div>
      </header>
      <main id="main" class="page" :class="pageClass" tabindex="-1">
        <PageBoundary><RouterView /></PageBoundary>
      </main>
      <footer class="site-foot">
        <span>嗟，来算 · {{ year }}</span>
        <span>{{
          state.health.mode === "local"
            ? "数据保存在本机"
            : "每日一题按北京时间"
        }}</span>
      </footer>
    </div>
  </div>

  <ConfirmDialog />

  <dialog
    ref="menu"
    class="modal mobile-menu"
    aria-label="全部导航"
    @click="closeOnBackdrop"
  >
    <div class="modal-panel">
      <div class="modal-top">
        <h2 class="modal-title">全部导航</h2>
        <button
          class="icon-btn"
          type="button"
          aria-label="关闭导航"
          @click="closeMenu"
        >
          <X :size="17" />
        </button>
      </div>
      <nav class="mobile-menu-list">
        <RouterLink
          v-for="item in nav"
          :key="item.key"
          :to="item.path === '/practice' ? practiceRoute : item.path"
          @click="closeMenu"
          >{{ item.label }}</RouterLink
        >
        <RouterLink to="/mailbox" @click="closeMenu">更新信箱</RouterLink>
        <RouterLink to="/invites" @click="closeMenu">邀请与资料</RouterLink>
        <RouterLink
          v-if="state.user && state.user.role !== 'user'"
          to="/admin"
          @click="closeMenu"
          >管理</RouterLink
        >
        <RouterLink v-if="!state.user" to="/auth" @click="closeMenu"
          >登录 / 注册</RouterLink
        >
      </nav>
      <div class="modal-actions">
        <RouterLink to="/practice" class="btn btn-primary" @click="closeMenu">
          继续练习 <ArrowRight :size="16" />
        </RouterLink>
      </div>
    </div>
  </dialog>

  <div class="toast-stack" aria-live="polite">
    <div
      v-if="state.toast"
      class="toast"
      :class="state.toastError ? 'toast--error' : 'toast--ok'"
      role="status"
    >
      {{ state.toast }}
      <button type="button" aria-label="关闭提示" @click="state.toast = ''">
        ×
      </button>
    </div>
  </div>
</template>
