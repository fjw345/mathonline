<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { useRoute } from "vue-router";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CircleHelp,
  Clock,
  Eye,
  Sparkles,
  Upload,
  X,
} from "lucide-vue-next";
import { api, toast, typeName, upload } from "../api";
import type { ImageAsset, MockItem, MockPaper } from "../types";
import ImageGallery from "../components/ImageGallery.vue";
import MarkdownContent from "../components/MarkdownContent.vue";
import { askConfirm } from "../ui";

const route = useRoute();
const paper = ref<MockPaper>();
const loading = ref(true);
const error = ref("");
const busy = ref(false);
const uploading = ref("");
const reviewing = ref("");
type Answer = { text: string; options: string[]; images: ImageAsset[] };
const answers = reactive<Record<string, Answer>>({});
const maxImages = 5;
function emptyAnswer(): Answer {
  return { text: "", options: [], images: [] };
}
const clock = ref(Date.now());
const startedAt = ref(Date.now());
let timer: ReturnType<typeof setInterval>;
const remaining = computed(() => {
  if (!paper.value || paper.value.status !== "ready") return 0;
  return Math.max(
    0,
    (paper.value.duration_minutes || 120) * 60000 -
      (clock.value - startedAt.value),
  );
});
const remainingText = computed(() => {
  const minutes = Math.floor(remaining.value / 60000);
  const seconds = Math.floor((remaining.value % 60000) / 1000);
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
});
const review = computed(() => paper.value?.status === "submitted");
const sections = computed(() => {
  const groups: { type: string; items: MockItem[] }[] = [];
  for (const item of paper.value?.items || []) {
    const last = groups[groups.length - 1];
    if (last && last.type === item.type) last.items.push(item);
    else groups.push({ type: item.type, items: [item] });
  }
  return groups;
});
const knowledgeNames = computed(() => {
  const names: Record<string, string> = {};
  for (const item of paper.value?.profile.knowledge || [])
    names[item.code] = item.name;
  for (const item of paper.value?.knowledge_summary || [])
    names[item.code] = item.name;
  return names;
});
function knowledgeName(code: string) {
  return knowledgeNames.value[code] || code;
}
function answerFor(item: MockItem) {
  if (review.value) {
    return {
      text: item.my_text || "",
      options: item.my_options || [],
      images: item.my_images || [],
    };
  }
  return answers[item.id] || emptyAnswer();
}
function ensure(item: MockItem) {
  return (answers[item.id] ??= emptyAnswer());
}
function toggleOption(item: MockItem, option: string) {
  const current = ensure(item);
  if (item.multiple) {
    current.options = current.options.includes(option)
      ? current.options.filter((value) => value !== option)
      : [...current.options, option];
  } else {
    current.options = [option];
  }
}
const answeredCount = computed(
  () =>
    (paper.value?.items || []).filter((item) => {
      const answer = answerFor(item);
      if (item.type === "choice") return answer.options.length > 0;
      return (
        !!answer.text.trim() ||
        (item.type === "solution" && answer.images.length > 0)
      );
    }).length,
);
const percent = computed(() =>
  paper.value && paper.value.max_score
    ? Math.round((paper.value.score / paper.value.max_score) * 100)
    : 0,
);
async function load() {
  loading.value = true;
  error.value = "";
  try {
    paper.value = await api<MockPaper>(
      "/mock/papers/" + encodeURIComponent(String(route.params.id)),
    );
    startedAt.value = Date.now();
    clock.value = Date.now();
    if (timer) clearInterval(timer);
    timer = setInterval(() => (clock.value = Date.now()), 1000);
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}
onMounted(load);
onBeforeUnmount(() => {
  if (timer) clearInterval(timer);
});
async function uploadImages(item: MockItem, event: Event) {
  const input = event.target as HTMLInputElement;
  const files = Array.from(input.files || []);
  input.value = "";
  if (!files.length || busy.value || uploading.value || review.value) return;
  const answer = ensure(item);
  if (answer.images.length + files.length > maxImages) {
    toast(`每题最多上传 ${maxImages} 张图片`, true);
    return;
  }
  uploading.value = item.id;
  try {
    for (const file of files)
      answer.images.push(await upload(file, "submission"));
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    uploading.value = "";
  }
}
function removeImage(item: MockItem, id: string) {
  const answer = ensure(item);
  answer.images = answer.images.filter((image) => image.id !== id);
}
async function submit() {
  const current = paper.value;
  if (!current || busy.value || uploading.value || review.value) return;
  if (!answeredCount.value) return;
  const unanswered = current.items.length - answeredCount.value;
  const ok = await askConfirm({
    title: "确认交卷？",
    body:
      (unanswered ? `还有 ${unanswered} 题未作答。` : "全部题目已作答。") +
      "交卷后不能修改答案；填空与解答题需要你逐题自评。",
    confirmLabel: "交卷",
    cancelLabel: "继续作答",
  });
  if (!ok) return;
  busy.value = true;
  try {
    const payload = current.items.map((item) => {
      const { text, options, images } = answerFor(item);
      return {
        item_id: item.id,
        text,
        options,
        image_ids: images.map((image) => image.id),
      };
    });
    paper.value = await api<MockPaper>(
      "/mock/papers/" + encodeURIComponent(current.id) + "/submission",
      {
        method: "PUT",
        body: JSON.stringify({ answers: payload }),
        signal: AbortSignal.timeout(240000),
      },
    );
    window.scrollTo({ top: 0, behavior: "smooth" });
    toast("已交卷，下面是判分与解析");
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    busy.value = false;
  }
}
async function mark(item: MockItem, result: "correct" | "incorrect") {
  const current = paper.value;
  if (!current) return;
  reviewing.value = item.id;
  try {
    paper.value = await api<MockPaper>(
      "/mock/papers/" +
        encodeURIComponent(current.id) +
        "/items/" +
        encodeURIComponent(item.id),
      {
        method: "PATCH",
        body: JSON.stringify({ result }),
        signal: AbortSignal.timeout(60000),
      },
    );
    toast(result === "correct" ? "已记为正确" : "已记为错误");
  } catch (e) {
    toast((e as Error).message, true);
  } finally {
    reviewing.value = "";
  }
}
function resultText(item: MockItem) {
  if (item.result === "correct") return "正确";
  if (item.result === "incorrect") return "错误";
  if (item.result === "pending") return "待自评";
  return "未作答";
}
function resultClass(item: MockItem) {
  if (item.result === "correct") return "tag-cyan";
  if (item.result === "incorrect") return "tag-danger";
  return "tag-ghost";
}
function myAnswer(item: MockItem) {
  const answer = answerFor(item);
  if (item.type === "choice") return answer.options.join("、") || "未作答";
  if (answer.text.trim()) return answer.text;
  return answer.images.length ? "见图片作答" : "未作答";
}
function correctAnswer(item: MockItem) {
  if (item.type === "choice")
    return (item.correct_options || []).join("、") || "暂无";
  return item.answer_text || "暂无";
}
</script>

<template>
  <div class="mock-paper-head">
    <div>
      <RouterLink to="/mock" class="back-link">← 考试预测</RouterLink>
      <h1 v-if="paper" class="mock-paper-title">{{ paper.title }}</h1>
      <div v-if="paper" class="mock-paper-meta">
        <span class="tag tag-ghost">{{ paper.subject }}</span>
        <span class="tag tag-ghost"
          >{{ paper.items.length }} 题 · {{ paper.max_score }} 分</span
        >
        <span class="tag tag-ghost"
          ><Clock :size="14" />{{ paper.duration_minutes }} 分钟</span
        >
        <span v-if="paper.ai_items" class="tag tag-cyan"
          ><Sparkles :size="14" />{{ paper.ai_items }} 道 AI 仿题</span
        >
      </div>
    </div>
    <div
      v-if="paper && !review"
      class="countdown"
      :class="{ 'is-warning': remaining < 300000 }"
    >
      <span>剩余时间</span>
      <strong>{{ remainingText }}</strong>
    </div>
  </div>

  <div v-if="loading" class="loading-panel">加载中…</div>
  <div v-else-if="error" class="empty-state" role="alert">
    <span class="empty-mark" aria-hidden="true">!</span>
    <h2 class="empty-title">模拟卷暂时无法打开</h2>
    <p class="empty-copy">{{ error }}</p>
    <button class="btn btn-primary" @click="load">重新加载</button>
  </div>
  <template v-else-if="paper">
    <section v-if="!review" class="mock-notice">
      <p>
        共 {{ paper.items.length }} 题，已作答
        <strong>{{ answeredCount }}</strong>
        题。交卷后显示参考答案、解析与按知识点统计的得分。
        <template v-if="paper.ai_items">
          AI
          仿题由模型依据同类往年题命制，已通过独立求解校验；如公式或答案有误，请按解析核对并反馈。
        </template>
      </p>
      <div class="inline">
        <span v-if="!answeredCount" class="text-source-note" style="margin: 0"
          >请至少作答一题后再交卷。</span
        >
        <button
          class="btn btn-primary"
          type="button"
          :disabled="busy || !!uploading || !answeredCount"
          @click="submit"
        >
          <ArrowRight :size="16" />{{ busy ? "判分中…" : "交卷并查看解析" }}
        </button>
      </div>
    </section>

    <section v-else class="paper-card score-hero">
      <div>
        <div class="big-score">
          {{ paper.score }}<span> / {{ paper.max_score }}</span>
        </div>
        <p>
          正确率 {{ percent }}% ·
          {{
            paper.submitted_at
              ? paper.submitted_at.slice(0, 16).replace("T", " ")
              : ""
          }}
        </p>
        <p class="text-source-note" style="margin: 0">
          待自评项的分数会在你标记后重算。
        </p>
      </div>
      <div v-if="paper.knowledge_summary.length">
        <div class="score-bars">
          <div
            v-for="point in paper.knowledge_summary"
            :key="point.code"
            class="score-bar-row"
          >
            <span>{{ point.name }}</span>
            <span class="bar-track">
              <span
                class="bar-fill"
                :class="{
                  'bar-fill--danger':
                    point.score / Math.max(1, point.max) < 0.6,
                }"
                :style="{
                  width:
                    Math.round((point.score / Math.max(1, point.max)) * 100) +
                    '%',
                }"
              ></span>
            </span>
            <b>{{ point.score }} / {{ point.max }}</b>
          </div>
        </div>
      </div>
    </section>

    <section
      v-if="paper.blueprint.rationale || paper.profile.welcome"
      class="paper-card"
      style="margin-top: 20px"
    >
      <div class="review-toolbar">
        <h2><Eye :size="18" /> 预测依据</h2>
        <span class="tag tag-ghost">模型蓝图</span>
      </div>
      <p v-if="paper.profile.welcome" class="answer-lock-note">
        {{ paper.profile.welcome }}
      </p>
      <p
        v-if="paper.blueprint.rationale"
        class="text-source-note"
        style="margin-top: 8px"
      >
        {{ paper.blueprint.rationale }}
      </p>
      <div v-if="paper.blueprint.emphasis?.length" class="knowledge-row">
        <span
          v-for="point in paper.blueprint.emphasis"
          :key="point.code"
          class="knowledge-chip"
          :title="point.reason"
          >{{ point.name }}</span
        >
      </div>
    </section>

    <section
      v-for="(section, sectionIndex) in sections"
      :key="section.type + sectionIndex"
      class="mock-section"
    >
      <div class="section-heading">
        <h2>
          {{ typeName(section.type) }}
          <span class="count">{{ section.items.length }}</span>
        </h2>
        <p>{{ section.items[0].points }} 分 / 题</p>
      </div>
      <article
        v-for="item in section.items"
        :key="item.id"
        class="paper-card mock-item"
        :class="{
          'mock-item-correct': item.result === 'correct',
          'mock-item-wrong': item.result === 'incorrect',
        }"
      >
        <div class="mock-item-head">
          <span class="q-no"
            >Q{{ String(item.position).padStart(2, "0") }}</span
          >
          <span class="tag tag-ghost"
            >{{ typeName(item.type) }}{{ item.multiple ? " · 多选" : "" }}</span
          >
          <span class="tag tag-ghost">{{ item.points }} 分</span>
          <span v-if="item.origin === 'ai'" class="tag tag-cyan"
            ><Sparkles :size="13" />AI 仿题</span
          >
          <span v-if="review" class="tag" :class="resultClass(item)">{{
            resultText(item)
          }}</span>
          <span v-if="review" class="text-source-note" style="margin: 0"
            >{{ item.score }} / {{ item.points }} 分</span
          >
        </div>
        <div v-if="item.knowledge_points.length" class="knowledge-row">
          <span
            v-for="code in item.knowledge_points"
            :key="code"
            class="knowledge-chip"
            >{{ knowledgeName(code) }}</span
          >
        </div>
        <div class="question-canvas">
          <MarkdownContent :source="item.question_text" />
        </div>
        <div v-if="!review" class="mock-answer">
          <div v-if="item.type === 'choice'" class="option-list">
            <button
              v-for="option in item.choice_options"
              :key="option"
              type="button"
              class="option"
              :class="{
                'is-selected': answerFor(item).options.includes(option),
              }"
              :aria-pressed="answerFor(item).options.includes(option)"
              :aria-label="`第 ${item.position} 题 选项 ${option}`"
              @click="toggleOption(item, option)"
            >
              <span class="option-key">{{ option }}</span>
              <span class="option-text">{{
                option.length > 2 ? option : ""
              }}</span>
              <span class="option-mark" aria-hidden="true"
                ><Check :size="15"
              /></span>
            </button>
          </div>
          <textarea
            v-else
            v-model="ensure(item).text"
            class="textarea"
            rows="4"
            maxlength="8000"
            style="margin-top: 12px; min-height: 110px"
            :placeholder="
              item.type === 'blank' ? '填写最终答案' : '写出关键步骤与结果'
            "
          ></textarea>
          <template v-if="item.type === 'solution'">
            <ImageGallery
              v-if="answerFor(item).images.length"
              :images="answerFor(item).images"
              label="我的作答"
              compact
              removable
              :disabled="busy || !!uploading"
              @remove="removeImage(item, $event)"
            />
            <div class="editor-actions">
              <label
                class="btn btn-secondary btn-sm upload-label"
                :class="{
                  disabled:
                    busy ||
                    !!uploading ||
                    answerFor(item).images.length >= maxImages,
                }"
              >
                <Upload :size="15" />{{
                  uploading === item.id ? "上传中…" : "上传作答图片"
                }}
                <input
                  class="sr-only"
                  type="file"
                  multiple
                  accept="image/jpeg,image/png,image/webp"
                  :aria-label="`上传第 ${item.position} 题作答图片`"
                  :disabled="
                    busy ||
                    !!uploading ||
                    answerFor(item).images.length >= maxImages
                  "
                  @change="uploadImages(item, $event)"
                />
              </label>
              <small class="muted" role="status"
                >{{ answerFor(item).images.length }} / {{ maxImages }} 张</small
              >
            </div>
          </template>
        </div>
        <template v-else>
          <div class="mock-review">
            <div class="review-answers">
              <div
                class="answer-block"
                :class="
                  item.type === 'choice'
                    ? item.result === 'correct'
                      ? 'is-right'
                      : 'is-wrong'
                    : ''
                "
              >
                <span>我的作答</span><strong>{{ myAnswer(item) }}</strong>
              </div>
              <div class="answer-block is-right">
                <span>参考答案</span>
                <strong v-if="item.type === 'choice'">{{
                  correctAnswer(item)
                }}</strong>
                <strong v-else
                  ><MarkdownContent
                    :source="item.answer_text || '暂无'"
                    math-fallback
                /></strong>
              </div>
            </div>
            <ImageGallery
              v-if="answerFor(item).images.length"
              :images="answerFor(item).images"
              label="我的作答"
              compact
            />
            <div v-if="item.explanation" class="explain">
              <strong>解析</strong>
              <MarkdownContent :source="item.explanation" />
            </div>
            <p v-if="item.feedback" class="text-source-note">
              {{ item.feedback }}
            </p>
            <div v-if="item.result === 'pending'" class="mock-self-check">
              <span class="text-source-note" style="margin: 0"
                ><CircleHelp :size="15" /> 对照答案后自评：</span
              >
              <button
                class="btn btn-secondary btn-sm"
                :disabled="reviewing === item.id"
                @click="mark(item, 'correct')"
              >
                <Check :size="15" />正确
              </button>
              <button
                class="btn btn-ghost btn-sm assessment-incorrect"
                :disabled="reviewing === item.id"
                @click="mark(item, 'incorrect')"
              >
                <X :size="15" />错误
              </button>
            </div>
          </div>
        </template>
      </article>
    </section>

    <div class="editor-actions" style="border-top: 0; margin-top: 24px">
      <RouterLink to="/mock" class="btn btn-secondary"
        ><ArrowLeft :size="16" />返回考试预测</RouterLink
      >
      <button
        v-if="!review"
        class="btn btn-primary"
        type="button"
        :disabled="busy || !!uploading || !answeredCount"
        @click="submit"
      >
        <ArrowRight :size="16" />{{ busy ? "判分中…" : "交卷并查看解析" }}
      </button>
      <RouterLink v-else to="/mock" class="btn btn-primary"
        >再生成一张 <ArrowRight :size="16"
      /></RouterLink>
    </div>
  </template>
</template>
