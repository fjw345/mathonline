<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ArrowRight,
  ChevronDown,
  Crown,
  Flame,
  HeartPulse,
  History,
  Play,
  SlidersHorizontal,
  Trophy,
} from "lucide-vue-next";
import { api, loadMe, state, toast, write } from "../api";
import type {
  SurvivalLeaderboardResponse,
  SurvivalOverview,
  SurvivalRun,
  SurvivalTrack,
} from "../types";
import { askConfirm } from "../ui";

const route = useRoute();
const router = useRouter();

const loading = ref(true);
const error = ref("");
const starting = ref("");
const ending = ref(false);
const tab = ref<"play" | "leaderboard">(
  route.query.tab === "leaderboard" ? "leaderboard" : "play",
);

const overview = ref<SurvivalOverview | null>(null);
const customOpen = ref(false);
const customFilters = ref({
  tag: "",
  year: "",
  type: "",
  knowledge: "",
  q: "",
});

const boardTrack = ref(
  typeof route.query.track === "string" && route.query.track
    ? route.query.track
    : "all-math",
);
const boardPeriod = ref<"week" | "month" | "all">("week");
const boardLoading = ref(false);
const boardError = ref("");
const board = ref<SurvivalLeaderboardResponse | null>(null);

const knowledgeGroups = computed(() => {
  const groups: {
    domain: string;
    items: SurvivalOverview["catalog"]["knowledge"];
  }[] = [];
  for (const item of overview.value?.catalog.knowledge || []) {
    const group = groups.find((entry) => entry.domain === item.domain);
    if (group) group.items.push(item);
    else groups.push({ domain: item.domain, items: [item] });
  }
  return groups;
});

function formatAccuracy(value: number | null) {
  if (value === null || Number.isNaN(value)) return "—";
  return Math.round(value * 1000) / 10 + "%";
}

function formatTime(iso: string | null) {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function endReasonLabel(reason: string) {
  return (
    (
      {
        hp_zero: "生命归零",
        exhausted: "题库已全部通关",
        abandoned: "主动结束",
      } as Record<string, string>
    )[reason] || "已结束"
  );
}

async function loadOverview() {
  loading.value = true;
  error.value = "";
  try {
    if (!state.sessionReady) await loadMe();
    overview.value = await api<SurvivalOverview>("/survival/overview");
    if (
      overview.value.tracks.length &&
      !overview.value.tracks.some((t) => t.id === boardTrack.value)
    ) {
      boardTrack.value = overview.value.tracks[0].id;
    }
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}

async function loadLeaderboard() {
  boardLoading.value = true;
  boardError.value = "";
  try {
    const params = new URLSearchParams({
      track_id: boardTrack.value,
      period: boardPeriod.value,
    });
    board.value = await api<SurvivalLeaderboardResponse>(
      "/survival/leaderboard?" + params.toString(),
    );
  } catch (e) {
    boardError.value = (e as Error).message;
  } finally {
    boardLoading.value = false;
  }
}

onMounted(async () => {
  await loadOverview();
  if (tab.value === "leaderboard") await loadLeaderboard();
});

watch(tab, (next) => {
  if (next === "leaderboard" && !board.value && !boardLoading.value) {
    loadLeaderboard();
  }
});

watch([boardTrack, boardPeriod], () => {
  if (tab.value === "leaderboard") loadLeaderboard();
});

function requireAuth() {
  if (state.user) return true;
  router.push("/auth?next=" + encodeURIComponent(route.fullPath));
  return false;
}

function trackDisabledReason(track: SurvivalTrack) {
  if (overview.value?.active_run) return "请先完成或结束当前进行中的挑战";
  if (!track.ready)
    return `可用选填题不足 ${overview.value?.min_candidates || 10} 道`;
  if (track.needs_ai && !overview.value?.public_ai_available)
    return overview.value?.public_ai_reason || "公共 AI 判题暂不可用";
  return "";
}

async function startRanked(track: SurvivalTrack) {
  if (!requireAuth()) return;
  const blocked = trackDisabledReason(track);
  if (blocked) {
    toast(blocked, true);
    return;
  }
  starting.value = track.id;
  try {
    const res = await write<{ run: SurvivalRun }>("/survival/runs", {
      mode: "ranked",
      track_id: track.id,
    });
    await router.push("/survival/runs/" + encodeURIComponent(res.run.id));
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    starting.value = "";
  }
}

async function startCustom() {
  if (!requireAuth()) return;
  if (overview.value?.active_run) {
    toast("请先完成或结束当前进行中的挑战", true);
    return;
  }
  starting.value = "custom";
  try {
    const payload: Record<string, string> = {};
    for (const [k, v] of Object.entries(customFilters.value)) {
      if (v.trim()) payload[k] = v.trim();
    }
    const res = await write<{ run: SurvivalRun }>("/survival/runs", {
      mode: "custom",
      filters: payload,
    });
    await router.push("/survival/runs/" + encodeURIComponent(res.run.id));
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    starting.value = "";
  }
}

async function abandonActive() {
  const active = overview.value?.active_run;
  if (!active) return;
  const ok = await askConfirm({
    title: "结束当前进行中的挑战？",
    body: `当前「${active.track_label}」已通过 ${active.passed_count} 题、剩余生命 ${active.hp} / ${active.max_hp}。结束后不可恢复。`,
    confirmLabel: "结束本轮",
    danger: true,
  });
  if (!ok) return;
  ending.value = true;
  try {
    await write(
      "/survival/runs/" + encodeURIComponent(active.id) + "/abandon",
      {},
    );
    toast("本轮挑战已结束");
    await loadOverview();
    if (tab.value === "leaderboard") await loadLeaderboard();
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    ending.value = false;
  }
}
</script>

<template>
  <div class="page-head">
    <div>
      <h1 class="page-title">生存模式</h1>
      <p class="page-lead">
        初始 8 点生命（上限 10）。选填答对 +0.5、错/不会 -1.0；解答全对
        +1.0、≥60% 保血 0、低分/不会 -1.0。
      </p>
    </div>
    <div class="head-actions">
      <button
        type="button"
        class="btn"
        :class="tab === 'play' ? 'btn-primary' : 'btn-secondary'"
        @click="tab = 'play'"
      >
        <Flame :size="16" />开始挑战
      </button>
      <button
        type="button"
        class="btn"
        :class="tab === 'leaderboard' ? 'btn-primary' : 'btn-secondary'"
        @click="tab = 'leaderboard'"
      >
        <Trophy :size="16" />排行榜
      </button>
    </div>
  </div>

  <div v-if="loading" class="loading-panel" role="status">加载中…</div>
  <div v-else-if="error" class="empty-state" role="alert">
    <span class="empty-mark" aria-hidden="true">!</span>
    <h2 class="empty-title">生存模式暂时无法加载</h2>
    <p class="empty-copy">{{ error }}</p>
    <button type="button" class="btn btn-primary" @click="loadOverview">
      重试
    </button>
  </div>

  <template v-else-if="overview">
    <section
      v-if="overview.active_run"
      class="paper-card survival-active-banner"
      aria-label="进行中的挑战"
    >
      <div class="survival-active-meta">
        <div class="inline">
          <span class="tag tag-signal">进行中</span>
          <span class="tag tag-ghost">{{
            overview.active_run.mode === "ranked" ? "计榜赛道" : "自由练习"
          }}</span>
        </div>
        <h2>{{ overview.active_run.track_label }}</h2>
        <p class="small-text muted">
          <HeartPulse :size="14" class="inline-icon" />
          剩余生命 {{ overview.active_run.hp }} /
          {{ overview.active_run.max_hp }} · 已通过
          {{ overview.active_run.passed_count }} 题（已结算
          {{ overview.active_run.settled_count }} /
          {{ overview.active_run.total_count }}）
        </p>
      </div>
      <div class="survival-active-actions">
        <RouterLink
          :to="'/survival/runs/' + encodeURIComponent(overview.active_run.id)"
          class="btn btn-primary"
        >
          <Play :size="16" />继续挑战
        </RouterLink>
        <button
          type="button"
          class="btn btn-ghost"
          :disabled="ending"
          @click="abandonActive"
        >
          {{ ending ? "结束中…" : "结束本轮" }}
        </button>
      </div>
    </section>

    <template v-if="tab === 'play'">
      <div
        v-if="!overview.public_ai_available"
        class="form-warning survival-notice"
        role="status"
      >
        公共 AI 判题当前未就绪（{{
          overview.public_ai_reason || "未配置"
        }}）：包含填空题或解答题的计榜赛道需公共模型支持。
      </div>

      <section class="survival-section">
        <div class="section-heading">
          <h2>预设上榜赛道</h2>
          <span class="small-text muted"
            >规则版本 {{ overview.rule_version }} · 计榜锁定公共模型判题</span
          >
        </div>

        <div class="survival-track-grid">
          <article
            v-for="track in overview.tracks"
            :key="track.id"
            class="paper-card survival-track-card"
          >
            <div class="survival-track-top">
              <span class="tag tag-cyan">{{
                track.needs_ai ? "选项 + 公共 AI" : "纯选项自动判分"
              }}</span>
              <span class="small-text muted"
                >共 {{ track.total_count }} 题</span
              >
            </div>
            <h3>{{ track.label }}</h3>
            <p class="survival-track-desc">{{ track.description }}</p>
            <p class="small-text muted">
              选择 {{ track.choice_count }} · 填空 {{ track.blank_count }} ·
              解答
              {{ track.solution_count }}
            </p>

            <div class="survival-track-best">
              <template v-if="track.best_run">
                <Crown :size="14" class="inline-icon" />
                个人最佳：<strong>{{ track.best_run.passed_count }}</strong> 题
                （{{ formatAccuracy(track.best_run.accuracy) }}）
              </template>
              <span v-else class="muted">个人最佳：暂无记录</span>
            </div>

            <div class="survival-track-foot">
              <button
                type="button"
                class="btn btn-primary"
                :disabled="
                  !!starting ||
                  !!overview.active_run ||
                  !track.ready ||
                  (track.needs_ai && !overview.public_ai_available)
                "
                @click="startRanked(track)"
              >
                {{
                  starting === track.id
                    ? "正在抽题…"
                    : !track.ready
                      ? `不足 ${overview.min_candidates} 题`
                      : "开始挑战"
                }}
                <ArrowRight v-if="starting !== track.id" :size="16" />
              </button>
              <button
                type="button"
                class="btn btn-ghost btn-sm"
                @click="
                  boardTrack = track.id;
                  tab = 'leaderboard';
                "
              >
                看榜单
              </button>
            </div>
          </article>
        </div>
      </section>

      <section class="paper-card survival-custom-card">
        <button
          type="button"
          class="survival-collapse-btn"
          :aria-expanded="customOpen"
          @click="customOpen = !customOpen"
        >
          <span class="inline">
            <SlidersHorizontal :size="18" />
            <strong>自由练习（不计榜）</strong>
            <span class="small-text muted"
              >自定义标签、年份、题型与知识点，至少需
              {{ overview.min_candidates }} 题</span
            >
          </span>
          <ChevronDown
            :size="18"
            class="collapse-arrow"
            :class="{ 'is-open': customOpen }"
          />
        </button>

        <div v-if="customOpen" class="survival-custom-body">
          <div class="survival-filter-grid">
            <label class="field">
              标签
              <select v-model="customFilters.tag" class="select">
                <option value="">全部标签</option>
                <option
                  v-for="tg in overview.catalog.tags"
                  :key="tg"
                  :value="tg"
                >
                  {{ tg }}
                </option>
              </select>
            </label>
            <label class="field">
              年份
              <select v-model="customFilters.year" class="select">
                <option value="">全部年份</option>
                <option
                  v-for="yr in overview.catalog.years"
                  :key="yr"
                  :value="String(yr)"
                >
                  {{ yr }} 年
                </option>
              </select>
            </label>
            <label class="field">
              题型
              <select v-model="customFilters.type" class="select">
                <option value="">全部题型（选 / 填 / 解答）</option>
                <option value="choice">仅选择题</option>
                <option value="blank">仅填空题</option>
                <option value="solution">仅解答题</option>
              </select>
            </label>
            <label class="field">
              知识点
              <select v-model="customFilters.knowledge" class="select">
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
              关键词
              <input
                v-model="customFilters.q"
                type="text"
                class="input"
                maxlength="60"
                placeholder="题号或题干关键词"
              />
            </label>
          </div>
          <div class="editor-actions" style="margin-top: 16px">
            <button
              type="button"
              class="btn btn-secondary"
              :disabled="!!starting || !!overview.active_run"
              @click="startCustom"
            >
              {{
                starting === "custom" ? "正在抽题…" : "开始自由挑战（不计榜）"
              }}
              <ArrowRight v-if="starting !== 'custom'" :size="16" />
            </button>
          </div>
        </div>
      </section>

      <section v-if="overview.recent_runs.length" class="survival-section">
        <div class="section-heading">
          <h2><History :size="18" class="inline-icon" /> 最近挑战记录</h2>
        </div>
        <div class="survival-history-list">
          <RouterLink
            v-for="run in overview.recent_runs"
            :key="run.id"
            :to="'/survival/runs/' + encodeURIComponent(run.id)"
            class="paper-card survival-history-row"
          >
            <div>
              <div class="inline">
                <strong>{{ run.track_label }}</strong>
                <span class="tag tag-ghost">{{
                  run.mode === "ranked" ? "计榜" : "自由"
                }}</span>
                <span class="tag tag-cyan">{{
                  endReasonLabel(run.end_reason)
                }}</span>
              </div>
              <p class="small-text muted">
                结束于 {{ formatTime(run.finished_at) }} · 剩余生命
                {{ run.hp }} / {{ run.max_hp }}
              </p>
            </div>
            <div class="survival-history-score">
              <strong>通过 {{ run.passed_count }} 题</strong>
              <span class="small-text muted"
                >已结算 {{ run.settled_count }} · 正确率
                {{ formatAccuracy(run.accuracy) }}</span
              >
            </div>
          </RouterLink>
        </div>
      </section>
    </template>

    <template v-else>
      <section class="paper-card survival-board-controls">
        <label class="field" style="min-width: 220px">
          赛道
          <select v-model="boardTrack" class="select" aria-label="选择榜单赛道">
            <option
              v-for="track in overview.tracks"
              :key="track.id"
              :value="track.id"
            >
              {{ track.label }}
            </option>
          </select>
        </label>
        <div class="survival-period-tabs" role="tablist" aria-label="榜单周期">
          <button
            v-for="p in [
              { id: 'week', label: '周榜' },
              { id: 'month', label: '月榜' },
              { id: 'all', label: '总榜' },
            ]"
            :key="p.id"
            type="button"
            role="tab"
            :aria-selected="boardPeriod === p.id"
            class="btn btn-sm"
            :class="boardPeriod === p.id ? 'btn-primary' : 'btn-ghost'"
            @click="boardPeriod = p.id as 'week' | 'month' | 'all'"
          >
            {{ p.label }}
          </button>
        </div>
      </section>

      <div v-if="boardLoading" class="loading-panel" role="status">
        加载榜单中…
      </div>
      <div v-else-if="boardError" class="empty-state" role="alert">
        <span class="empty-mark" aria-hidden="true">!</span>
        <h2 class="empty-title">排行榜加载失败</h2>
        <p class="empty-copy">{{ boardError }}</p>
        <button type="button" class="btn btn-primary" @click="loadLeaderboard">
          重试
        </button>
      </div>
      <template v-else-if="board">
        <p class="small-text muted survival-board-note">
          规则版本 {{ board.rule_version }} · 周榜/月榜按北京时间划分 ·
          同分依次按正确率、剩余生命、结算时间排序 · 共 {{ board.total }} 人上榜
        </p>

        <div v-if="state.user" class="paper-card survival-my-rank">
          <template v-if="board.my_entry">
            <span class="tag tag-signal"
              >我的排名 #{{ board.my_entry.rank }}</span
            >
            <span>
              通过 <strong>{{ board.my_entry.passed_count }}</strong> 题 ·
              正确率 {{ formatAccuracy(board.my_entry.accuracy) }} · 剩余生命
              {{ board.my_entry.hp }} / {{ board.my_entry.max_hp }}
            </span>
          </template>
          <span v-else class="small-text muted"
            >你在该赛道本周期暂无上榜成绩（完成至少 1
            题的预设赛道挑战即可入榜）。</span
          >
        </div>

        <div v-if="!board.items.length" class="empty-state">
          <span class="empty-mark" aria-hidden="true"
            ><Trophy :size="22"
          /></span>
          <h2 class="empty-title">本榜暂无成绩</h2>
          <p class="empty-copy">完成该赛道的生存挑战后，即可登上排行榜。</p>
          <button type="button" class="btn btn-primary" @click="tab = 'play'">
            去挑战
          </button>
        </div>
        <div v-else class="paper-card survival-board-table-wrap">
          <table class="survival-board-table">
            <thead>
              <tr>
                <th>名次</th>
                <th>同学</th>
                <th>通过题数</th>
                <th>正确率</th>
                <th>剩余生命</th>
                <th>结算时间</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="entry in board.items"
                :key="entry.user_id"
                :class="{ 'is-me': entry.is_me }"
              >
                <td>
                  <span
                    class="survival-rank-num"
                    :class="{ 'is-top': entry.rank <= 3 }"
                    >#{{ entry.rank }}</span
                  >
                </td>
                <td>
                  <div class="survival-user-cell">
                    <span class="avatar avatar-sm">
                      <img
                        v-if="entry.avatar_url"
                        :src="entry.avatar_url"
                        alt=""
                      />
                      <template v-else>{{
                        entry.nickname.slice(0, 1) || "同"
                      }}</template>
                    </span>
                    <span>{{ entry.nickname }}</span>
                    <span v-if="entry.is_me" class="tag tag-signal">我</span>
                  </div>
                </td>
                <td>
                  <strong>{{ entry.passed_count }}</strong>
                  <span class="small-text muted">
                    / {{ entry.settled_count }}</span
                  >
                </td>
                <td>{{ formatAccuracy(entry.accuracy) }}</td>
                <td>{{ entry.hp }} / {{ entry.max_hp }}</td>
                <td class="small-text muted">
                  {{ formatTime(entry.finished_at) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </template>
  </template>
</template>
