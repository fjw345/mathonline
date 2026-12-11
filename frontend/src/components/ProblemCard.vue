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
      <div class="pc-meta">
        <template v-if="showTags !== false && problem.tags.length">
          <span
            v-for="tag in problem.tags.slice(0, 2)"
            :key="tag"
            class="pc-source"
            >{{ tag }}</span
          >
        </template>
        <span v-if="problem.year" class="pc-year">{{ problem.year }}</span>
        <span class="pc-type">
          {{ typeName(problem.type) }}{{ problem.multiple ? " · 多选" : "" }}
        </span>
        <template
          v-if="showKnowledge !== false && problem.knowledge_points.length"
        >
          <span
            v-for="item in problem.knowledge_points.slice(0, 2)"
            :key="item.code"
            class="pc-kp"
            >{{ item.name }}</span
          >
        </template>
      </div>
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
    <div class="pc-foot">
      <h3 class="pc-title">{{ problem.title }}</h3>
      <ArrowUpRight class="pc-arrow" :size="15" aria-hidden="true" />
    </div>
  </RouterLink>
</template>
