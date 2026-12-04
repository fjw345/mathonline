<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{
  page: number;
  pages: number;
}>();
const emit = defineEmits<{ change: [page: number] }>();

type Entry = number | "gap";

const entries = computed<Entry[]>(() => {
  const total = Math.max(1, props.pages);
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  const current = Math.min(total, Math.max(1, props.page));
  const pages = new Set<number>([1, total]);
  for (let n = current - 1; n <= current + 1; n++) {
    if (n > 1 && n < total) pages.add(n);
  }
  if (current <= 4) [2, 3, 4, 5].forEach((n) => pages.add(n));
  if (current >= total - 3)
    [total - 4, total - 3, total - 2, total - 1].forEach((n) => pages.add(n));
  const sorted = [...pages].sort((a, b) => a - b);
  const result: Entry[] = [];
  sorted.forEach((n, index) => {
    if (index > 0 && n - sorted[index - 1] > 1) result.push("gap");
    result.push(n);
  });
  return result;
});

function go(page: number) {
  if (page < 1 || page > props.pages || page === props.page) return;
  emit("change", page);
}
</script>

<template>
  <nav v-if="pages > 1" class="pagination" aria-label="分页">
    <button
      type="button"
      class="page-btn"
      :disabled="page <= 1"
      aria-label="上一页"
      @click="go(page - 1)"
    >
      ‹
    </button>
    <template v-for="(entry, index) in entries" :key="index">
      <span v-if="entry === 'gap'" class="page-btn" aria-hidden="true">…</span>
      <button
        v-else
        type="button"
        class="page-btn"
        :class="{ 'is-current': entry === page }"
        :aria-current="entry === page ? 'page' : undefined"
        :disabled="entry === page"
        @click="go(entry)"
      >
        {{ entry }}
      </button>
    </template>
    <button
      type="button"
      class="page-btn"
      :disabled="page >= pages"
      aria-label="下一页"
      @click="go(page + 1)"
    >
      ›
    </button>
  </nav>
</template>
