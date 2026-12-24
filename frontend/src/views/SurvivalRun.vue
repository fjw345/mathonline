<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  CircleHelp,
  Flag,
  HeartPulse,
  LockKeyhole,
  RotateCcw,
  Sparkles,
  Trophy,
  Upload,
  X,
  XCircle,
} from "lucide-vue-next";
import { api, loadMe, state, toast, typeName, upload, write } from "../api";
import type {
  ImageAsset,
  SurvivalItem,
  SurvivalRun,
  SurvivalRunDetail,
  SurvivalSubmitResponse,
} from "../types";
import AnswerImageWithBoxes, {
  type BoxedPoint,
} from "../components/AnswerImageWithBoxes.vue";
import ImageGallery from "../components/ImageGallery.vue";
import MarkdownContent from "../components/MarkdownContent.vue";
import { askConfirm } from "../ui";

const route = useRoute();
const router = useRouter();

const loading = ref(true);
const error = ref("");
const submitting = ref(false);
const advancing = ref(false);
const abandoning = ref(false);

const run = ref<SurvivalRun | null>(null);
const currentItem = ref<SurvivalItem | null>(null);
const detail = ref<SurvivalRunDetail | null>(null);

const selectedOptions = ref<string[]>([]);
const textInput = ref("");
const uploadedImages = ref<ImageAsset[]>([]);
const uploadingImage = ref(false);
const activePoint = ref<number | null>(null);
const aiUnavailableReason = ref("");
const voidNotice = ref("");

const runId = computed(() => String(route.params.id || ""));
const hpPercent = computed(() => {
  if (!run.value || !run.value.max_hp) return 0;
  return Math.max(0, Math.min(100, (run.value.hp / run.value.max_hp) * 100));
});
const hpTier = computed(() => {
  if (!run.value) return "healthy";
  if (run.value.hp <= 2.5) return "critical";
  if (run.value.hp <= 4.5) return "low";
  return "healthy";
});

function formatAccuracy(value: number | null) {
  if (value === null || Number.isNaN(value)) return "—";
  return Math.round(value * 1000) / 10 + "%";
}

function endReasonLabel(reason: string) {
  return (
    (
      {
        hp_zero: "生命归零",
        exhausted: "本轮题库已全部完成",
        abandoned: "主动结束",
      } as Record<string, string>
    )[reason] || "已结束"
  );
}

function outcomeLabel(item: SurvivalItem) {
  if (item.status === "voided") return "题目作废（不扣血）";
  if (item.outcome === "correct") return `判定正确 · 生命 +${item.hp_delta}`;
  if (item.outcome === "partial")
    return `部分通过（${item.score} / ${item.max_score}）· 生命不变`;
  if (item.outcome === "give_up")
    return `已选择「不会」· 生命 ${item.hp_delta}`;
  if (item.outcome === "incorrect") return `判定未通过 · 生命 ${item.hp_delta}`;
  return "";
}

function boxedPointsFor(item: SurvivalItem): BoxedPoint[] {
  const pts = item.grading_detail?.points || [];
  if (!item.answer?.images.length) return [];
  const result: BoxedPoint[] = [];
  pts.forEach((p, index) => {
    if (p.box) result.push({ index, box: p.box, hit: p.hit });
  });
  return result;
}

function locateBox(index: number) {
  activePoint.value = index;
  document
    .getElementById("survival-box-" + index)
    ?.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

function locatePointItem(index: number) {
  activePoint.value = index;
  document
    .getElementById("survival-point-" + index)
    ?.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

function gradingSourceLabel(source: string) {
  return (
    (
      {
        choice: "选项比对",
        algorithm: "数值/格式算法",
        ai: "AI 判题",
        give_up: "不会",
      } as Record<string, string>
    )[source] || ""
  );
}

function draftKey(id: string, seq: number) {
  return `mathonline:survival-draft:${state.user?.id || "guest"}:${id}:${seq}`;
}

function loadDraft() {
  activePoint.value = null;
  if (!run.value || !currentItem.value) return;
  try {
    const raw = localStorage.getItem(
      draftKey(run.value.id, currentItem.value.seq),
    );
    if (!raw) {
      selectedOptions.value = [];
      textInput.value = "";
      uploadedImages.value = [];
      return;
    }
    const parsed = JSON.parse(raw);
    selectedOptions.value = Array.isArray(parsed.options) ? parsed.options : [];
    textInput.value = typeof parsed.text === "string" ? parsed.text : "";
    uploadedImages.value = Array.isArray(parsed.images) ? parsed.images : [];
  } catch {
    selectedOptions.value = [];
    textInput.value = "";
    uploadedImages.value = [];
  }
}

function saveDraft() {
  if (!run.value || !currentItem.value) return;
  if (currentItem.value.status !== "current") return;
  try {
    localStorage.setItem(
      draftKey(run.value.id, currentItem.value.seq),
      JSON.stringify({
        options: selectedOptions.value,
        text: textInput.value,
        images: uploadedImages.value,
      }),
    );
  } catch {
    // 忽略本地存储空间异常
  }
}

function clearDraft(id: string, seq: number) {
  try {
    localStorage.removeItem(draftKey(id, seq));
  } catch {
    // ignore
  }
}

watch([selectedOptions, textInput, uploadedImages], saveDraft, { deep: true });

async function handleImageFiles(event: Event) {
  const input = event.target as HTMLInputElement;
  const selected = Array.from(input.files || []);
  if (!selected.length) return;
  if (uploadedImages.value.length + selected.length > 5) {
    toast("每份作答最多上传 5 张图片", true);
    input.value = "";
    return;
  }
  uploadingImage.value = true;
  try {
    for (const file of selected) {
      const image = await upload(file, "submission");
      uploadedImages.value.push(image);
    }
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    uploadingImage.value = false;
    input.value = "";
  }
}

async function loadRun() {
  loading.value = true;
  error.value = "";
  aiUnavailableReason.value = "";
  voidNotice.value = "";
  try {
    if (!state.sessionReady) await loadMe();
    if (!state.user) {
      await router.replace("/auth?next=" + encodeURIComponent(route.fullPath));
      return;
    }
    const info = await api<SurvivalRunDetail>(
      "/survival/runs/" + encodeURIComponent(runId.value),
    );
    detail.value = info;
    run.value = info.run;

    if (info.run.status === "active") {
      const active = await api<{
        run: SurvivalRun | null;
        current_item: SurvivalItem | null;
      }>("/survival/runs/active");
      if (active.run && active.run.id === info.run.id) {
        run.value = active.run;
        currentItem.value = active.current_item;
        if (active.run.status === "finished") {
          detail.value = await api<SurvivalRunDetail>(
            "/survival/runs/" + encodeURIComponent(runId.value),
          );
          run.value = detail.value.run;
          currentItem.value = null;
        } else {
          loadDraft();
        }
      } else {
        currentItem.value = null;
      }
    } else {
      currentItem.value = null;
    }
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}

onMounted(loadRun);
watch(runId, loadRun);

function toggleOption(option: string) {
  if (!currentItem.value || currentItem.value.status !== "current") return;
  if (currentItem.value.multiple) {
    selectedOptions.value = selectedOptions.value.includes(option)
      ? selectedOptions.value.filter((v) => v !== option)
      : [...selectedOptions.value, option];
  } else {
    selectedOptions.value = [option];
  }
}

function optionDetail(option: string) {
  return option.length > 2 ? option : "";
}

async function submitAnswer(giveUp = false) {
  if (!run.value || !currentItem.value || submitting.value) return;
  if (giveUp) {
    const ok = await askConfirm({
      title: "确认本题「不会」？",
      body: "选择「不会」将直接扣除 1.0 点生命，加入错题清单并解锁参考答案。",
      confirmLabel: "确认扣血并看答案",
      danger: true,
    });
    if (!ok) return;
  }
  submitting.value = true;
  aiUnavailableReason.value = "";
  voidNotice.value = "";
  try {
    const res = await api<SurvivalSubmitResponse>(
      `/survival/runs/${encodeURIComponent(run.value.id)}/submit`,
      {
        method: "POST",
        body: JSON.stringify({
          seq: currentItem.value.seq,
          selected_options: selectedOptions.value,
          text: textInput.value,
          image_ids: uploadedImages.value.map((img) => img.id),
          give_up: giveUp,
        }),
        signal: AbortSignal.timeout(180000),
      },
    );
    run.value = res.run;
    currentItem.value = res.item;
    activePoint.value = null;
    if (!res.available) {
      aiUnavailableReason.value =
        res.reason || "判题服务暂时不可用，未扣生命，请重试。";
      return;
    }
    clearDraft(res.run.id, res.item.seq);
    uploadedImages.value = [];
    if (res.voided) {
      voidNotice.value = res.reason || "题目已更新或下架，本题作废不扣生命。";
    }
    await loadMe();
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    submitting.value = false;
  }
}

async function goNext() {
  if (!run.value || advancing.value) return;
  advancing.value = true;
  aiUnavailableReason.value = "";
  voidNotice.value = "";
  try {
    const res = await write<{
      run: SurvivalRun;
      current_item: SurvivalItem | null;
    }>(`/survival/runs/${encodeURIComponent(run.value.id)}/next`, {});
    run.value = res.run;
    currentItem.value = res.current_item;
    if (res.run.status === "finished") {
      detail.value = await api<SurvivalRunDetail>(
        "/survival/runs/" + encodeURIComponent(res.run.id),
      );
      run.value = detail.value.run;
    } else {
      loadDraft();
    }
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    advancing.value = false;
  }
}

async function finishToSummary() {
  if (!run.value) return;
  detail.value = await api<SurvivalRunDetail>(
    "/survival/runs/" + encodeURIComponent(run.value.id),
  );
  run.value = detail.value.run;
  currentItem.value = null;
}

async function abandon() {
  if (!run.value || abandoning.value) return;
  const ok = await askConfirm({
    title: "结束本轮生存挑战？",
    body:
      run.value.settled_count > 0
        ? `当前已通过 ${run.value.passed_count} 题、剩余生命 ${run.value.hp} / ${run.value.max_hp}。结束后不可继续本轮。`
        : "尚未结算任何题目，主动结束不会进入排行榜。",
    confirmLabel: "确认结束",
    danger: true,
  });
  if (!ok) return;
  abandoning.value = true;
  try {
    const res = await write<{ run: SurvivalRun }>(
      `/survival/runs/${encodeURIComponent(run.value.id)}/abandon`,
      {},
    );
    run.value = res.run;
    await finishToSummary();
    toast("挑战已结束");
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    abandoning.value = false;
  }
}

const isSettled = computed(
  () =>
    currentItem.value?.status === "settled" ||
    currentItem.value?.status === "voided",
);
</script>

<template>
  <div class="page-head">
    <div>
      <div class="inline" style="margin-bottom: 6px">
        <RouterLink to="/survival" class="btn btn-ghost btn-sm">
          <ArrowLeft :size="15" />返回生存模式大厅
        </RouterLink>
        <span v-if="run" class="tag tag-ghost">{{
          run.mode === "ranked" ? "计榜挑战 · 公共模型" : "自由练习 · 不计榜"
        }}</span>
      </div>
      <h1 class="page-title">{{ run ? run.track_label : "生存挑战" }}</h1>
    </div>
    <div v-if="run && run.status === 'active'" class="head-actions">
      <button
        type="button"
        class="btn btn-ghost"
        :disabled="abandoning || submitting"
        @click="abandon"
      >
        <Flag :size="15" />{{ abandoning ? "结束中…" : "结束本轮" }}
      </button>
    </div>
  </div>

  <div v-if="loading" class="loading-panel" role="status">加载中…</div>
  <div v-else-if="error" class="empty-state" role="alert">
    <span class="empty-mark" aria-hidden="true">!</span>
    <h2 class="empty-title">无法打开挑战记录</h2>
    <p class="empty-copy">{{ error }}</p>
    <div class="editor-actions">
      <button type="button" class="btn btn-primary" @click="loadRun">
        重试
      </button>
      <RouterLink to="/survival" class="btn btn-secondary">返回大厅</RouterLink>
    </div>
  </div>

  <template v-else-if="run && run.status === 'active' && currentItem">
    <section class="paper-card survival-hud" aria-label="生存状态栏">
      <div class="survival-hp-wrap">
        <div class="survival-hp-label">
          <span class="inline">
            <HeartPulse :size="18" />
            <strong>生命值</strong>
          </span>
          <strong class="survival-hp-num"
            >{{ run.hp }} / {{ run.max_hp }}</strong
          >
        </div>
        <div
          class="survival-hp-bar"
          role="progressbar"
          :aria-valuenow="run.hp"
          aria-valuemin="0"
          :aria-valuemax="run.max_hp"
        >
          <div
            class="survival-hp-fill"
            :class="`is-${hpTier}`"
            :style="{ width: hpPercent + '%' }"
          ></div>
        </div>
      </div>
      <div class="survival-hud-stats">
        <span class="tag tag-signal"
          >第 {{ currentItem.seq + 1 }} / {{ run.total_count }} 题</span
        >
        <span class="tag tag-cyan">通过 {{ run.passed_count }}</span>
        <span class="tag tag-ghost"
          >正确率 {{ formatAccuracy(run.accuracy) }}</span
        >
      </div>
    </section>

    <section class="paper-card problem-paper" style="margin-top: 18px">
      <div class="problem-card-head">
        <span class="tag tag-cyan"
          >{{ typeName(currentItem.problem_type)
          }}{{ currentItem.multiple ? " · 多选" : "" }}</span
        >
        <span v-if="currentItem.year" class="tag tag-ghost">{{
          currentItem.year
        }}</span>
        <span class="tag tag-ghost">#{{ currentItem.problem_id }}</span>
      </div>
      <h2 class="problem-title">{{ currentItem.title }}</h2>
      <div v-if="currentItem.knowledge_points.length" class="knowledge-row">
        <span
          v-for="kp in currentItem.knowledge_points"
          :key="kp.code"
          class="knowledge-chip"
          >{{ kp.name }}</span
        >
      </div>
      <div v-if="currentItem.tags.length" class="tag-row">
        <span v-for="tg in currentItem.tags" :key="tg">#{{ tg }}</span>
      </div>
      <div class="question-canvas">
        <MarkdownContent :source="currentItem.question_text" />
      </div>
    </section>

    <section class="review-workspace" aria-label="作答与参考答案">
      <div class="review-toolbar">
        <h2>作答区</h2>
        <span class="small-text muted">
          <LockKeyhole v-if="!isSettled" :size="14" class="inline-icon" />{{
            isSettled ? "本题已结算，答案已解锁" : "提交结算成功后解锁参考答案"
          }}
        </span>
      </div>

      <div
        class="review-columns"
        :class="{ 'has-reference': isSettled && currentItem.answer }"
      >
        <section class="paper-card answer-editor">
          <div class="section-heading compact">
            <h2>我的作答</h2>
            <span class="tag tag-ghost">{{
              currentItem.problem_type === "choice"
                ? "选项自动判分"
                : currentItem.problem_type === "solution"
                  ? run.mode === "ranked"
                    ? "公共 AI 逐点判分"
                    : "AI 逐点判分"
                  : run.mode === "ranked"
                    ? "算法 / 公共 AI 判题"
                    : "算法 / AI 判题"
            }}</span>
          </div>

          <div
            v-if="aiUnavailableReason"
            class="result-feedback warn"
            role="status"
          >
            <AlertTriangle :size="24" aria-hidden="true" />
            <div>
              <strong>判题服务暂不可用（未扣生命）</strong>
              <p>{{ aiUnavailableReason }} 你可直接修改后重试或再次提交。</p>
            </div>
          </div>

          <div
            v-if="voidNotice || currentItem.status === 'voided'"
            class="result-feedback warn"
            role="status"
          >
            <AlertTriangle :size="24" aria-hidden="true" />
            <div>
              <strong>本题已作废（不扣生命）</strong>
              <p>{{ voidNotice || "题目已更新或下架，请直接进入下一题。" }}</p>
            </div>
          </div>

          <div
            v-else-if="currentItem.status === 'settled'"
            class="result-feedback"
            :class="
              currentItem.outcome === 'correct'
                ? 'correct'
                : currentItem.outcome === 'partial'
                  ? 'warn'
                  : 'incorrect'
            "
            role="status"
          >
            <CheckCircle2
              v-if="currentItem.outcome === 'correct'"
              :size="24"
              aria-hidden="true"
            />
            <AlertTriangle
              v-else-if="currentItem.outcome === 'partial'"
              :size="24"
              aria-hidden="true"
            />
            <XCircle v-else :size="24" aria-hidden="true" />
            <div>
              <strong>{{ outcomeLabel(currentItem) }}</strong>
              <p>
                当前生命：{{ run.hp }} / {{ run.max_hp }}
                <template v-if="currentItem.grading_source">
                  · 判分方式：{{
                    gradingSourceLabel(currentItem.grading_source)
                  }}
                </template>
                <template v-if="currentItem.grading_model">
                  （{{ currentItem.grading_model }}）
                </template>
              </p>
            </div>
          </div>

          <template v-if="!isSettled">
            <div
              v-if="currentItem.problem_type === 'choice'"
              class="option-list"
              role="group"
              aria-label="选项"
              style="margin-top: 14px"
            >
              <button
                v-for="option in currentItem.choice_options"
                :key="option"
                type="button"
                class="option"
                :class="{ 'is-selected': selectedOptions.includes(option) }"
                :disabled="submitting"
                @click="toggleOption(option)"
              >
                <span class="option-key">{{ option }}</span>
                <span class="option-text">{{ optionDetail(option) }}</span>
                <span class="option-mark" aria-hidden="true"
                  ><Check :size="15"
                /></span>
              </button>
            </div>
            <div v-else style="margin-top: 14px">
              <label for="survival-text-input" class="field-label">{{
                currentItem.problem_type === "solution"
                  ? "填写解答过程或拍照上传手写过程"
                  : "填写填空答案或拍照上传（支持数字、分数或 LaTeX）"
              }}</label>
              <textarea
                id="survival-text-input"
                v-model="textInput"
                class="textarea answer-textarea"
                :rows="currentItem.problem_type === 'solution' ? 6 : 4"
                maxlength="20000"
                :disabled="submitting || uploadingImage"
                :placeholder="
                  currentItem.problem_type === 'solution'
                    ? '输入解题步骤与最终结论，或点击下方上传手写照片'
                    : '输入答案，例如 1/2、\\frac{1}{2} 或 x=2'
                "
              ></textarea>
              <ImageGallery
                v-if="uploadedImages.length"
                :images="uploadedImages"
                label="我的作答"
                compact
                removable
                :disabled="submitting || uploadingImage"
                @remove="
                  (id) =>
                    (uploadedImages = uploadedImages.filter(
                      (img) => img.id !== id,
                    ))
                "
              />
            </div>

            <div class="editor-actions" style="margin-top: 16px">
              <label
                v-if="currentItem.problem_type !== 'choice'"
                class="btn btn-secondary upload-label"
                :class="{ disabled: submitting || uploadingImage }"
                ><Upload :size="16" />{{
                  uploadingImage ? "上传中…" : "上传图片"
                }}<input
                  type="file"
                  multiple
                  accept="image/jpeg,image/png,image/webp"
                  :disabled="submitting || uploadingImage"
                  @change="handleImageFiles"
              /></label>
              <div class="filter-actions">
                <button
                  type="button"
                  class="btn btn-ghost"
                  :disabled="submitting || uploadingImage"
                  @click="submitAnswer(true)"
                >
                  <CircleHelp :size="16" />不会（-1.0）
                </button>
                <button
                  type="button"
                  class="btn btn-primary"
                  :disabled="submitting || uploadingImage"
                  @click="submitAnswer(false)"
                >
                  {{ submitting ? "判题中…" : "提交答案" }}
                  <ArrowRight v-if="!submitting" :size="16" />
                </button>
              </div>
            </div>
          </template>

          <template v-else>
            <div class="submission-preview" style="margin-top: 14px">
              <p
                v-if="currentItem.submitted_text"
                class="preserve-text submitted-text"
              >
                {{
                  currentItem.problem_type === "choice"
                    ? "我的选项："
                    : "我的作答："
                }}{{ currentItem.submitted_text }}
              </p>
              <p
                v-else-if="!currentItem.submitted_images?.length"
                class="small-text muted"
              >
                未填写作答（已选「不会」或题目作废）
              </p>
              <ImageGallery
                v-if="currentItem.submitted_images?.length"
                :images="currentItem.submitted_images"
                label="我的作答"
                compact
              />
            </div>

            <section
              v-if="
                currentItem.grading_detail?.transcript ||
                currentItem.grading_detail?.points?.length
              "
              class="ai-grading"
              aria-label="AI 判分明细"
            >
              <div class="ai-grading-heading">
                <Sparkles :size="16" aria-hidden="true" />
                <h3>AI 判分明细</h3>
                <span
                  v-if="currentItem.grading_detail?.points?.length"
                  class="ai-score"
                  >{{ currentItem.score }} / {{ currentItem.max_score }}</span
                >
              </div>
              <div
                v-if="currentItem.grading_detail?.transcript"
                class="ai-transcript"
              >
                <h4>图片作答转写</h4>
                <MarkdownContent
                  class="ai-transcript-content"
                  :source="currentItem.grading_detail.transcript"
                />
              </div>
              <ul
                v-if="currentItem.grading_detail?.points?.length"
                class="ai-points"
              >
                <li
                  v-for="(pt, idx) in currentItem.grading_detail.points"
                  :id="'survival-point-' + idx"
                  :key="idx"
                  class="ai-point"
                  :class="[
                    pt.hit ? 'is-hit' : 'is-miss',
                    {
                      'is-clickable':
                        pt.box && currentItem.answer?.images.length,
                      'is-active': idx === activePoint,
                    },
                  ]"
                  @click="
                    pt.box &&
                    currentItem.answer?.images.length &&
                    locateBox(idx)
                  "
                >
                  <span class="ai-point-mark" aria-hidden="true">
                    <Check v-if="pt.hit" :size="13" />
                    <X v-else :size="13" />
                  </span>
                  <div class="ai-point-body">
                    <MarkdownContent class="ai-point-text" :source="pt.point" />
                    <small class="ai-point-status">{{
                      pt.hit ? "命中" : "未命中"
                    }}</small>
                    <MarkdownContent
                      v-if="pt.note"
                      class="ai-point-note"
                      :source="pt.note"
                    />
                  </div>
                </li>
              </ul>
            </section>
            <div class="editor-actions" style="margin-top: 16px">
              <button
                type="button"
                class="btn btn-primary"
                :disabled="advancing"
                @click="run.hp <= 0 ? finishToSummary() : goNext()"
              >
                {{
                  advancing
                    ? "加载下一题…"
                    : run.hp <= 0
                      ? "查看本轮结算"
                      : "下一题"
                }}
                <ArrowRight :size="16" />
              </button>
            </div>
          </template>
        </section>

        <aside
          v-if="isSettled && currentItem.answer"
          class="paper-card reference-panel"
          aria-label="参考答案"
        >
          <div class="review-toolbar">
            <div class="inline">
              <h2>参考答案</h2>
              <span class="tag tag-cyan">已解锁</span>
            </div>
          </div>
          <div class="reference-body" style="margin-top: 14px">
            <p v-if="currentItem.answer.provenance" class="small-text muted">
              {{ currentItem.answer.provenance }}
            </p>
            <p
              v-if="currentItem.answer.correct_options.length"
              class="answer-choice"
            >
              正确选项：{{ currentItem.answer.correct_options.join("、") }}
            </p>
            <div v-if="currentItem.answer.text" class="answer-content">
              <MarkdownContent :source="currentItem.answer.text" />
            </div>
            <div v-if="boxedPointsFor(currentItem).length" class="answer-boxes">
              <AnswerImageWithBoxes
                :images="currentItem.answer.images"
                :points="boxedPointsFor(currentItem)"
                :active-index="activePoint"
                label="参考答案"
                @select="locatePointItem"
              />
            </div>
            <ImageGallery
              v-else-if="currentItem.answer.images.length"
              :images="currentItem.answer.images"
              label="参考答案"
            />
          </div>
        </aside>
      </div>
    </section>
  </template>

  <template v-else-if="run && detail">
    <section class="paper-card survival-summary-card">
      <div class="survival-summary-head">
        <div>
          <div class="inline">
            <span class="tag tag-signal">{{
              endReasonLabel(run.end_reason)
            }}</span>
            <span class="tag tag-cyan">{{
              detail.ranked_eligible ? "已计入排行榜" : "仅个人记录（未入榜）"
            }}</span>
          </div>
          <h2>本轮挑战结算</h2>
          <p class="small-text muted">
            规则版本 {{ run.rule_version }}
            <template v-if="run.grading_model">
              · 模型 {{ run.grading_model }}
            </template>
          </p>
        </div>
        <div class="survival-summary-actions">
          <RouterLink to="/survival" class="btn btn-primary">
            <RotateCcw :size="16" />再来一轮
          </RouterLink>
          <RouterLink
            v-if="run.mode === 'ranked' && run.track_id"
            :to="`/survival?tab=leaderboard&track=${encodeURIComponent(run.track_id)}`"
            class="btn btn-secondary"
          >
            <Trophy :size="16" />查看排行榜
          </RouterLink>
        </div>
      </div>

      <div class="survival-stat-grid">
        <div class="survival-stat-box">
          <span class="small-text muted">通过题数</span>
          <strong>{{ run.passed_count }}</strong>
        </div>
        <div class="survival-stat-box">
          <span class="small-text muted">已结算题数</span>
          <strong>{{ run.settled_count }}</strong>
        </div>
        <div class="survival-stat-box">
          <span class="small-text muted">正确率</span>
          <strong>{{ formatAccuracy(run.accuracy) }}</strong>
        </div>
        <div class="survival-stat-box">
          <span class="small-text muted">结束生命</span>
          <strong>{{ run.hp }} / {{ run.max_hp }}</strong>
        </div>
      </div>
    </section>

    <section class="survival-section">
      <div class="section-heading">
        <h2>本轮作答复盘（{{ detail.items.length }} 题）</h2>
      </div>
      <div v-if="!detail.items.length" class="empty-state">
        <p class="empty-copy">本轮尚未作答任何题目。</p>
      </div>
      <div v-else class="survival-review-list">
        <article
          v-for="item in detail.items"
          :key="item.id"
          class="paper-card survival-review-item"
        >
          <div class="survival-review-top">
            <div class="inline">
              <span class="tag tag-ghost">#{{ item.seq + 1 }}</span>
              <span class="tag tag-cyan">{{
                typeName(item.problem_type)
              }}</span>
              <span
                class="tag"
                :class="
                  item.outcome === 'correct'
                    ? 'tag-signal'
                    : item.outcome === 'partial'
                      ? 'tag-warn'
                      : item.status === 'voided'
                        ? 'tag-ghost'
                        : 'tag-danger'
                "
                >{{ outcomeLabel(item) || item.status }}</span
              >
              <span v-if="item.grading_source" class="small-text muted">{{
                gradingSourceLabel(item.grading_source)
              }}</span>
            </div>
            <RouterLink
              :to="'/problems/' + encodeURIComponent(item.problem_id)"
              class="btn btn-ghost btn-sm"
              >去普通练习复习</RouterLink
            >
          </div>
          <h3>{{ item.title }}</h3>
          <div class="survival-review-q">
            <MarkdownContent :source="item.question_text" />
          </div>
          <div v-if="item.answer" class="survival-review-a">
            <p v-if="item.submitted_text" class="small-text">
              <strong>我的作答：</strong>{{ item.submitted_text }}
            </p>
            <ImageGallery
              v-if="item.submitted_images?.length"
              :images="item.submitted_images"
              label="我的作答"
              compact
            />
            <div v-if="item.grading_detail?.transcript" class="ai-transcript">
              <h4>图片作答转写</h4>
              <MarkdownContent
                class="ai-transcript-content"
                :source="item.grading_detail.transcript"
              />
            </div>
            <ul v-if="item.grading_detail?.points?.length" class="ai-points">
              <li
                v-for="(pt, idx) in item.grading_detail.points"
                :key="idx"
                class="ai-point"
                :class="pt.hit ? 'is-hit' : 'is-miss'"
              >
                <span class="ai-point-mark" aria-hidden="true">
                  <Check v-if="pt.hit" :size="13" />
                  <X v-else :size="13" />
                </span>
                <div class="ai-point-body">
                  <MarkdownContent class="ai-point-text" :source="pt.point" />
                  <small class="ai-point-status">{{
                    pt.hit ? "命中" : "未命中"
                  }}</small>
                  <MarkdownContent
                    v-if="pt.note"
                    class="ai-point-note"
                    :source="pt.note"
                  />
                </div>
              </li>
            </ul>
            <p v-if="item.answer.correct_options.length" class="small-text">
              <strong>正确选项：</strong
              >{{ item.answer.correct_options.join("、") }}
            </p>
            <div v-if="item.answer.text" class="small-text">
              <strong>参考解析：</strong>
              <MarkdownContent :source="item.answer.text" />
            </div>
          </div>
        </article>
      </div>
    </section>
  </template>
</template>
