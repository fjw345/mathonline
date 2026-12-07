<script setup lang="ts">
import { computed, ref, onMounted, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ArrowRight,
  Camera,
  Heart,
  Check,
  LoaderCircle,
  RefreshCw,
} from "lucide-vue-next";
import { api, write, loadMe, state, toast, statusName } from "../api";
import { askConfirm } from "../ui";
import type {
  AiKeyStatus,
  Analysis,
  Problem,
  Solution,
  Notification,
  User,
} from "../types";
import ProblemCard from "../components/ProblemCard.vue";
import Pagination from "../components/Pagination.vue";

const route = useRoute(),
  router = useRouter();
const tab = ref(String(route.query.tab || "history"));
const loading = ref(true),
  error = ref(""),
  items = ref<Problem[]>([]),
  solutions = ref<Solution[]>([]),
  notifications = ref<Notification[]>([]),
  page = ref(1),
  total = ref(0);
const analysis = ref<Analysis>();
const reportBusy = ref(false);
const aiKey = ref<AiKeyStatus>();
const aiKeyInput = ref("");
const aiProvider = ref("openai");
const aiModel = ref("");
const aiVisionModel = ref("");
const aiKeySaving = ref(false);
const nickname = ref("");
const settings = ref(false),
  saving = ref(false);
const avatarBusy = ref(false);
const mastering = ref<string[]>([]);
const domainNames: Record<string, string> = {
  calculus: "高等数学",
  linear_algebra: "线性代数",
  probability: "概率论",
};
function domainName(value: string) {
  return domainNames[value] || value;
}
function percent(value: number | null) {
  return value === null ? "—" : Math.round(value * 100) + "%";
}
function accuracyWidth(value: number | null) {
  return (value === null ? 0 : Math.max(4, Math.round(value * 100))) + "%";
}
const tabs = [
  { id: "history", label: "练习记录" },
  { id: "mistakes", label: "错题" },
  { id: "analysis", label: "学情分析" },
  { id: "likes", label: "喜欢" },
  { id: "solutions", label: "我的题解" },
  { id: "notifications", label: "消息" },
  { id: "ai", label: "AI 设置" },
];
const pages = computed(() => Math.max(1, Math.ceil(total.value / 12)));
const initial = computed(() => state.user?.nickname?.slice(0, 1) || "同");
const roleName = computed(() => {
  const role = state.user?.role;
  return role === "admin" ? "管理员" : role === "moderator" ? "审核员" : "学员";
});
const weakest = computed(() => analysis.value?.stats.weakest?.[0]);
const accuracy = computed(() => {
  const totals = analysis.value?.stats.totals;
  if (!totals) return "—";
  const graded = totals.correct + totals.incorrect;
  return graded ? Math.round((totals.correct / graded) * 100) + "%" : "—";
});

async function loadAnalysis() {
  analysis.value = await api<Analysis>("/me/analysis");
}
async function loadAiKey() {
  aiKey.value = await api<AiKeyStatus>("/me/ai-key");
  aiProvider.value = aiKey.value.provider || "openai";
  aiModel.value = aiKey.value.model || "";
  aiVisionModel.value = aiKey.value.vision_model || "";
}
async function saveAiKey() {
  if (!aiKeyInput.value.trim()) return;
  aiKeySaving.value = true;
  try {
    aiKey.value = await write<AiKeyStatus>(
      "/me/ai-key",
      {
        api_key: aiKeyInput.value.trim(),
        provider: aiProvider.value,
        model: aiModel.value.trim(),
        vision_model: aiVisionModel.value.trim(),
      },
      "PUT",
    );
    aiKeyInput.value = "";
    toast("已切换为自定义模型");
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    aiKeySaving.value = false;
  }
}
async function removeAiKey() {
  const ok = await askConfirm({
    title: "恢复公共模型？",
    body: "个人模型配置与加密保存的密钥会删除，之后按公共模型调用。",
    confirmLabel: "恢复公共模型",
    danger: true,
  });
  if (!ok) return;
  try {
    aiKey.value = await api<AiKeyStatus>("/me/ai-key", { method: "DELETE" });
    toast("已恢复公共模型");
  } catch (e) {
    toast((e as Error).message, true);
  }
}
async function generateReport(refresh = false) {
  reportBusy.value = true;
  try {
    analysis.value = await api<Analysis>(
      "/me/analysis" + (refresh ? "?refresh=true" : ""),
      { method: "POST", signal: AbortSignal.timeout(180000) },
    );
    toast("AI 诊断已更新");
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    reportBusy.value = false;
  }
}
async function saveProfile() {
  saving.value = true;
  try {
    state.user = await write(
      "/me/profile",
      { nickname: nickname.value },
      "PATCH",
    );
    settings.value = false;
    toast("昵称已更新");
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    saving.value = false;
  }
}
async function uploadAvatar(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  if (
    !["image/jpeg", "image/png", "image/webp"].includes(file.type) ||
    file.size > 2 * 1024 * 1024
  ) {
    toast("请选择 2 MB 以内的 JPG、PNG 或 WebP 图片", true);
    input.value = "";
    return;
  }
  avatarBusy.value = true;
  const form = new FormData();
  form.append("file", file);
  try {
    const data = await api<{ user: User }>("/me/avatar", {
      method: "POST",
      body: form,
      signal: AbortSignal.timeout(60000),
    });
    state.user = data.user;
    toast("头像已更新");
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    avatarBusy.value = false;
    input.value = "";
  }
}
async function logout() {
  try {
    await api("/auth/logout", { method: "POST" });
    state.user = null;
    router.push("/");
    toast("已退出登录");
  } catch (e) {
    toast((e as Error).message, true);
  }
}
async function master(p: Problem) {
  mastering.value.push(p.id);
  try {
    await api("/me/mistakes/" + encodeURIComponent(p.id), { method: "DELETE" });
    items.value = items.value.filter((item) => item.id !== p.id);
    total.value = Math.max(0, total.value - 1);
    state.stats.mistakes = Math.max(0, state.stats.mistakes - 1);
    toast("已移出错题");
    if (page.value > 1 && page.value > Math.ceil(total.value / 12)) {
      page.value--;
    } else {
      await load();
    }
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    mastering.value = mastering.value.filter((id) => id !== p.id);
  }
}
async function load() {
  loading.value = true;
  error.value = "";
  try {
    await loadMe();
    if (!state.user) return;
    items.value = [];
    solutions.value = [];
    if (tab.value === "analysis") {
      await loadAnalysis();
    } else if (tab.value === "ai") {
      await loadAiKey();
    } else if (tab.value === "notifications") {
      notifications.value = await api("/me/notifications");
    } else if (tab.value === "solutions") {
      solutions.value = await api("/me/solutions");
    } else if (tab.value === "likes") {
      const data = await api("/me/likes");
      items.value = data.problems;
      solutions.value = data.solutions;
      total.value = items.value.length;
    } else {
      const data = await api(
        "/me/history?scope=" +
          (tab.value === "mistakes" ? "mistakes" : "all") +
          "&page=" +
          page.value,
      );
      items.value = data.items;
      total.value = data.total;
    }
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}
onMounted(load);
watch(tab, () => {
  page.value = 1;
  if (tab.value === "analysis") analysis.value = undefined;
  router.replace({ query: { tab: tab.value } });
  load();
});
watch(page, load);
async function read(n: Notification) {
  try {
    await api("/me/notifications/" + encodeURIComponent(n.id), {
      method: "PATCH",
      body: "{}",
    });
    n.is_read = true;
  } catch (e) {
    toast((e as Error).message, true);
  }
}
function turn(next: number) {
  page.value = next;
}
</script>

<template>
  <div class="page-head">
    <div>
      <h1 class="page-title">我的学习</h1>
    </div>
    <div class="head-actions">
      <RouterLink to="/practice" class="btn btn-secondary">继续练习</RouterLink>
      <RouterLink to="/" class="btn btn-primary"
        >去题库 <ArrowRight :size="16"
      /></RouterLink>
    </div>
  </div>

  <div v-if="!state.user && !loading" class="empty-state">
    <span class="empty-mark" aria-hidden="true">⌁</span>
    <h2 class="empty-title">请先登录</h2>
    <p class="empty-copy">登录后查看作答、错题和喜欢的内容。</p>
    <RouterLink to="/auth?next=/me" class="btn btn-primary"
      >登录 / 注册</RouterLink
    >
  </div>

  <template v-else>
    <div v-if="state.user" class="profile-bar">
      <label
        class="avatar avatar-lg avatar-upload"
        :class="{ 'is-busy': avatarBusy }"
        title="更换头像"
      >
        <img v-if="state.user.avatar_url" :src="state.user.avatar_url" alt="" />
        <template v-else>{{ initial }}</template>
        <span class="avatar-upload-mark" aria-hidden="true">
          <LoaderCircle v-if="avatarBusy" :size="13" class="avatar-spin" />
          <Camera v-else :size="13" />
        </span>
        <input
          class="sr-only"
          type="file"
          accept="image/jpeg,image/png,image/webp"
          aria-label="上传头像"
          :disabled="avatarBusy"
          @change="uploadAvatar"
        />
      </label>
      <div class="profile-bar-main">
        <strong>{{ state.user.nickname }}</strong>
        <span
          >{{ state.user.email }} · {{ roleName }} · 累计打卡
          {{ state.stats.checkins }} 天</span
        >
      </div>
      <div class="profile-bar-actions">
        <button
          class="btn btn-secondary btn-sm"
          type="button"
          @click="
            settings = !settings;
            nickname = state.user?.nickname || '';
          "
        >
          编辑昵称
        </button>
        <button class="btn btn-ghost btn-sm" type="button" @click="logout">
          退出登录
        </button>
      </div>
    </div>

    <form
      v-if="settings"
      class="paper-card"
      style="margin-top: 16px; display: grid; gap: 14px"
      @submit.prevent="saveProfile"
    >
      <label class="field"
        >昵称<input
          v-model.trim="nickname"
          class="input"
          required
          maxlength="30"
      /></label>
      <div class="filter-actions">
        <button type="button" class="btn btn-ghost" @click="settings = false">
          取消
        </button>
        <button class="btn btn-primary" :disabled="saving">
          {{ saving ? "保存中…" : "保存" }}
        </button>
      </div>
    </form>

    <div class="stats-grid">
      <div class="stat-card">
        <span>已练习</span>
        <strong>{{ state.stats.practiced }}<small> 题</small></strong>
      </div>
      <div class="stat-card">
        <span>曾做对</span>
        <strong>{{ state.stats.correct }}<small> 题</small></strong>
      </div>
      <div class="stat-card">
        <span>待复习错题</span>
        <strong>{{ state.stats.mistakes }}<small> 题</small></strong>
      </div>
      <div class="stat-card">
        <span>打卡天数</span>
        <strong>{{ state.stats.checkins }}<small> 天</small></strong>
      </div>
    </div>

    <div class="me-tabs" role="tablist" aria-label="学习内容">
      <button
        v-for="t in tabs"
        :key="t.id"
        class="me-tab"
        :class="{ 'is-active': tab === t.id }"
        type="button"
        role="tab"
        :aria-selected="tab === t.id"
        @click="tab = t.id"
      >
        {{ t.label }}
      </button>
    </div>

    <div class="tab-panel">
      <div v-if="loading" class="loading-panel">加载中…</div>
      <div v-else-if="error" class="empty-state" role="alert">
        <span class="empty-mark" aria-hidden="true">!</span>
        <h2 class="empty-title">数据暂时无法加载</h2>
        <p class="empty-copy">{{ error }}</p>
        <button class="btn btn-primary" @click="load">重试</button>
      </div>

      <template v-else-if="tab === 'ai'">
        <div class="me-summary">
          <section class="paper-card">
            <div class="review-toolbar">
              <h2>当前模型</h2>
              <span
                class="tag"
                :class="aiKey?.configured ? 'tag-cyan' : 'tag-ghost'"
                >{{ aiKey?.configured ? "自定义模型" : "公共模型" }}</span
              >
            </div>
            <div class="ai-status">
              <span class="status-dot"></span>
              <span v-if="aiKey?.configured"
                >{{ aiKey.provider || "原配置" }} /
                {{ aiKey.model || "默认模型" }} · {{ aiKey.hint }}</span
              >
              <span v-else
                >公共模型：{{ aiKey?.public_model || "未配置" }}（{{
                  aiKey?.public_available
                    ? "已配置，未验证连接"
                    : "未启用或配置不全"
                }}）</span
              >
            </div>
            <p class="answer-lock-note">
              默认使用公共模型，无需填写密钥。也可配置自己的模型，用于 AI
              判题、学情分析、模拟卷与一题多练；费用由你的模型账号承担。
            </p>
            <p v-if="aiKey?.reason" class="form-warning">{{ aiKey.reason }}</p>
            <p
              v-if="aiKey?.configured && aiKey.updated_at"
              class="text-source-note"
            >
              {{ aiKey.updated_at.slice(0, 19).replace("T", " ") }} 更新
            </p>
            <button
              v-if="aiKey?.configured"
              class="btn btn-danger btn-sm"
              type="button"
              style="margin-top: 14px"
              @click="removeAiKey"
            >
              恢复公共模型
            </button>
          </section>
          <section class="paper-card">
            <div class="review-toolbar">
              <h2>配置个人模型</h2>
              <span class="tag tag-ghost">可选</span>
            </div>
            <form class="ai-key-form" @submit.prevent="saveAiKey">
              <label class="field"
                >服务商<select
                  v-model="aiProvider"
                  class="select"
                  aria-label="服务商"
                >
                  <option value="openai">OpenAI</option>
                  <option value="deepseek">DeepSeek</option>
                </select></label
              >
              <label class="field"
                >文字模型<input
                  v-model.trim="aiModel"
                  class="input"
                  required
                  maxlength="120"
                  placeholder="填写账号可用的模型名称"
              /></label>
              <label class="field"
                >图片模型（可选）<input
                  v-model.trim="aiVisionModel"
                  class="input"
                  maxlength="120"
                  placeholder="支持图片输入的模型名称"
              /></label>
              <p class="text-source-note" style="margin: 0">
                图片模型留空时使用公共图片服务；未配置公共图片服务则改用自检。
              </p>
              <label class="field"
                >新的 API 密钥<input
                  v-model.trim="aiKeyInput"
                  class="input"
                  type="password"
                  autocomplete="off"
                  spellcheck="false"
                  placeholder="sk-..."
                  required
              /></label>
              <div class="ai-key-actions">
                <button class="btn btn-primary" :disabled="aiKeySaving">
                  {{ aiKeySaving ? "保存中…" : "保存并使用自定义模型" }}
                </button>
              </div>
              <p class="text-source-note" style="margin: 0">
                密钥加密保存且不回显。提交作答不会自动调用 AI，你选择 AI
                判题后才会发送作答。
              </p>
            </form>
          </section>
        </div>
      </template>

      <template v-else-if="tab === 'analysis'">
        <div v-if="!analysis" class="loading-panel">正在统计…</div>
        <template v-else>
          <div class="me-summary">
            <section class="paper-card">
              <div class="review-toolbar">
                <h2>学情汇总</h2>
                <span class="tag tag-ghost">全部记录</span>
              </div>
              <div
                class="stats-grid"
                style="grid-template-columns: 1fr 1fr; margin-top: 16px"
              >
                <div class="stat-card">
                  <span>已判分</span>
                  <strong
                    >{{
                      analysis.stats.totals.correct +
                      analysis.stats.totals.incorrect
                    }}<small> 题</small></strong
                  >
                </div>
                <div class="stat-card">
                  <span>正确率</span>
                  <strong>{{ accuracy }}</strong>
                </div>
              </div>
              <p class="answer-lock-note">
                最需加强：<strong v-if="weakest">{{ weakest.name }}</strong
                ><span v-else>完成更多练习后生成</span>
                <template v-if="weakest">
                  · 正确率 {{ percent(weakest.accuracy) }}</template
                >
              </p>
              <RouterLink
                v-if="weakest"
                :to="'/practice?knowledge=' + weakest.code"
                class="btn btn-secondary btn-sm"
                style="margin-top: 12px"
                >针对练习 <ArrowRight :size="15"
              /></RouterLink>
            </section>
            <section class="paper-card">
              <div class="review-toolbar">
                <h2>错题当前状态</h2>
                <span class="tag">{{ analysis.stats.totals.mistakes }} 题</span>
              </div>
              <p class="answer-lock-note">
                做对不会自动移出，需在错题页标记「已掌握」。历史作答与答案解锁都会保留。
              </p>
              <RouterLink
                to="/me?tab=mistakes"
                class="btn btn-secondary btn-sm"
                style="margin-top: 12px"
                >去处理错题 <ArrowRight :size="15"
              /></RouterLink>
            </section>
          </div>

          <div v-if="!analysis.stats.knowledge.length" class="empty-state">
            <span class="empty-mark" aria-hidden="true">∅</span>
            <h2 class="empty-title">还没有可分析的练习记录</h2>
            <p class="empty-copy">
              做几道带知识点的题目后再来看；已做过的题会自动计入统计。
            </p>
            <RouterLink to="/practice" class="btn btn-primary"
              >去练习 <ArrowRight :size="16"
            /></RouterLink>
          </div>
          <template v-else>
            <section class="analysis-block">
              <h2>知识点掌握</h2>
              <p class="text-source-note" style="margin: 0 0 10px">
                {{ analysis.stats.knowledge.length }} 个知识点 ·
                按正确率与错题数判断薄弱环节
              </p>
              <div class="table-wrap">
                <table class="knowledge-table">
                  <thead>
                    <tr>
                      <th scope="col">知识点</th>
                      <th scope="col">正确率</th>
                      <th scope="col">已判分</th>
                      <th scope="col">错题</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr
                      v-for="item in analysis.stats.knowledge"
                      :key="item.code"
                    >
                      <td>
                        <strong>{{ item.name }}</strong>
                        <small class="muted">
                          · {{ domainName(item.domain) }}</small
                        >
                      </td>
                      <td>
                        <div class="accuracy-cell">
                          <span class="bar-track" style="flex: 1">
                            <span
                              class="bar-fill"
                              :style="{ width: accuracyWidth(item.accuracy) }"
                            ></span>
                          </span>
                          <small>{{ percent(item.accuracy) }}</small>
                        </div>
                      </td>
                      <td>{{ item.graded }}</td>
                      <td>{{ item.mistakes }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <p
                v-if="analysis.stats.variant_totals.practiced"
                class="text-source-note"
              >
                一题多练：做过
                {{ analysis.stats.variant_totals.practiced }} 道变式题，做对
                {{ analysis.stats.variant_totals.correct }} 道。
              </p>
            </section>

            <section v-if="analysis.stats.mock.length" class="analysis-block">
              <h2>模拟卷成绩</h2>
              <div class="paper-list">
                <div
                  v-for="paper in analysis.stats.mock"
                  :key="paper.paper_id"
                  class="paper-row"
                >
                  <div>
                    <h3>
                      <RouterLink :to="'/mock/' + paper.paper_id">{{
                        paper.title
                      }}</RouterLink>
                    </h3>
                    <p class="muted">
                      {{ paper.subject }} ·
                      {{ paper.knowledge.length }} 个知识点
                    </p>
                  </div>
                  <div class="muted">已交卷</div>
                  <div class="score-chip">
                    {{ paper.score }} / {{ paper.max_score }}
                  </div>
                  <div class="row-actions">
                    <RouterLink
                      :to="'/mock/' + paper.paper_id"
                      class="btn btn-secondary btn-sm"
                      >查看解析</RouterLink
                    >
                  </div>
                </div>
              </div>
            </section>

            <section class="analysis-block">
              <div class="ai-report">
                <div class="ai-report-head">
                  <h3>AI 学情诊断</h3>
                  <button
                    v-if="analysis.available"
                    class="btn btn-secondary btn-sm"
                    type="button"
                    :disabled="reportBusy"
                    @click="generateReport(!!analysis.report)"
                  >
                    <RefreshCw :size="15" />{{
                      reportBusy
                        ? "生成中…"
                        : analysis.report
                          ? "重新生成"
                          : "生成 AI 诊断"
                    }}
                  </button>
                </div>
                <template v-if="analysis.report">
                  <p class="ai-summary">{{ analysis.report.summary }}</p>
                  <div
                    v-if="analysis.report.strengths.length"
                    class="report-block"
                  >
                    <h3>相对掌握较好</h3>
                    <ul>
                      <li
                        v-for="item in analysis.report.strengths"
                        :key="item.code"
                      >
                        <strong>{{ item.name }}</strong
                        >：{{ item.reason }}
                      </li>
                    </ul>
                  </div>
                  <div
                    v-if="analysis.report.weaknesses.length"
                    class="report-block"
                  >
                    <h3>需要重点补的</h3>
                    <ul>
                      <li
                        v-for="item in analysis.report.weaknesses"
                        :key="item.code"
                      >
                        <strong>{{ item.name }}</strong
                        >：{{ item.reason }}
                        <span v-if="item.suggestion"
                          ><br /><em>建议：{{ item.suggestion }}</em></span
                        >
                      </li>
                    </ul>
                  </div>
                  <div v-if="analysis.report.plan.length" class="report-block">
                    <h3>一周练习计划</h3>
                    <ol>
                      <li
                        v-for="(step, index) in analysis.report.plan"
                        :key="index"
                      >
                        {{ step }}
                      </li>
                    </ol>
                  </div>
                  <p class="text-source-note">
                    由 {{ analysis.report.model || "模型" }} 生成 ·
                    仅依据你的练习统计
                  </p>
                </template>
                <p v-else-if="!analysis.available" class="text-source-note">
                  {{ analysis.reason || "AI 诊断暂不可用，先看上面的统计。" }}
                </p>
                <p v-else class="text-source-note">
                  点击「生成 AI
                  诊断」，模型会结合正确率与错题分布指出薄弱知识点，并给出复习计划。
                </p>
              </div>
            </section>
          </template>
        </template>
      </template>

      <template v-else>
        <div v-if="items.length" class="card-grid">
          <div v-for="p in items" :key="p.id" class="me-card-wrap">
            <ProblemCard :problem="p" />
            <button
              v-if="tab === 'mistakes'"
              class="btn btn-ghost btn-sm me-card-remove"
              :disabled="mastering.includes(p.id)"
              @click="master(p)"
            >
              <Check :size="15" />已掌握，移出错题
            </button>
          </div>
        </div>

        <div v-for="s in solutions" :key="s.id" class="solution-card">
          <div class="solution-head">
            <span class="tag tag-ghost">{{ statusName(s.status) }}</span>
            <span class="solution-author">{{ s.author }}</span>
            <span class="solution-date">{{ s.created_at.slice(0, 10) }}</span>
          </div>
          <p class="solution-body preserve-text">{{ s.body || "图片题解" }}</p>
          <RouterLink
            :to="'/problems/' + s.problem_id"
            class="text-btn"
            style="margin-top: 10px"
            >查看题目 <ArrowRight :size="15"
          /></RouterLink>
        </div>

        <div v-if="tab === 'notifications'" class="notification-list">
          <button
            v-for="n in notifications"
            :key="n.id"
            type="button"
            class="notification-row"
            :class="{ 'is-unread': !n.is_read }"
            @click="read(n)"
          >
            <span class="notification-dot" aria-hidden="true"></span>
            <p>
              {{ n.event === "like" ? "题解收到点赞" : "题解收到评论" }}
              <small
                >{{ n.created_at.slice(0, 16).replace("T", " ") }} ·
                {{ n.is_read ? "已读" : "点击标记已读" }}</small
              >
            </p>
          </button>
        </div>

        <div
          v-if="
            !items.length &&
            !solutions.length &&
            (tab !== 'notifications' || !notifications.length)
          "
          class="empty-state"
        >
          <span class="empty-mark" aria-hidden="true">
            <Heart v-if="tab === 'likes'" :size="20" />
            <template v-else>∅</template>
          </span>
          <h2 class="empty-title">
            {{
              tab === "notifications"
                ? "暂无消息"
                : tab === "solutions"
                  ? "暂无题解"
                  : tab === "likes"
                    ? "暂无喜欢的内容"
                    : tab === "mistakes"
                      ? "错题本是空的"
                      : "还没有练习记录"
            }}
          </h2>
          <p class="empty-copy">
            {{
              tab === "mistakes"
                ? "答错或点「不会」的题目会进入这里，标记「已掌握」才移出。"
                : tab === "likes"
                  ? "在题目页点击「收藏」，喜欢的内容会出现在这里。"
                  : tab === "solutions"
                    ? "做对当前版本题目后可以发布题解，审核通过后公开。"
                    : "从题库开始练习，提交后会留下记录。"
            }}
          </p>
          <RouterLink to="/" class="btn btn-primary"
            >查看题库 <ArrowRight :size="16"
          /></RouterLink>
        </div>

        <Pagination
          v-if="(tab === 'history' || tab === 'mistakes') && total > 12"
          :page="page"
          :pages="pages"
          @change="turn"
        />
      </template>
    </div>
  </template>
</template>
