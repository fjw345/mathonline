<script setup lang="ts">
import { computed } from "vue";
import { ArrowUpRight } from "lucide-vue-next";
import { typeName } from "../api";
import type { Problem } from "../types";
import MarkdownContent from "./MarkdownContent.vue";

const props = withDefaults(
  defineProps<{
    problem: Problem;
    showTags?: boolean;
    showKnowledge?: boolean;
    showProgress?: boolean;
  }>(),
  { showTags: true, showKnowledge: true, showProgress: true },
);

const status = computed(() => {
  const progress = props.problem.progress;
  if (!progress) return { text: "未作答", className: "" };
  if (progress.outdated)
    return { text: "题目已更新", className: "status-pending" };
  if (progress.result === "pending")
    return { text: "待自检", className: "status-pending" };
  if (progress.result === "correct")
    return { text: "已做对", className: "status-correct" };
  return { text: "错误", className: "status-wrong" };
});
</script>

<template>
  <RouterLink :to="'/problems/' + problem.id" class="problem-card">
    <div class="pc-top">
      <span class="tag tag-ghost">
        {{ typeName(problem.type) }}{{ problem.multiple ? " · 多选" : "" }}
      </span>
      <span class="pc-year">{{ problem.year }}</span>
      <span
        v-if="showProgress !== false"
        class="pc-status"
        :class="status.className"
        >{{ status.text }}</span
      >
    </div>
    <div class="pc-preview">
      <MarkdownContent
        v-if="problem.question_text"
        :source="problem.question_text"
        compact
      />
      <p v-else class="pc-preview-missing">本题文字版整理中</p>
    </div>
    <h3 class="pc-title">{{ problem.title }}</h3>
    <div
      v-if="showKnowledge !== false && problem.knowledge_points.length"
      class="pc-knowledge"
    >
      <span
        v-for="item in problem.knowledge_points.slice(0, 2)"
        :key="item.code"
        class="knowledge-chip"
        >{{ item.name }}</span
      >
    </div>
    <div v-if="showTags !== false && problem.tags.length" class="pc-tags">
      <span v-for="tag in problem.tags.slice(0, 2)" :key="tag">#{{ tag }}</span>
      <ArrowUpRight :size="14" aria-hidden="true" />
    </div>
  </RouterLink>
</template>
