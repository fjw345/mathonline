<script setup lang="ts">
import type { AiGradingBox, ImageAsset } from "../types";

export interface BoxedPoint {
  index: number;
  box: AiGradingBox;
  hit: boolean;
}

const props = defineProps<{
  images: ImageAsset[];
  points: BoxedPoint[];
  activeIndex?: number | null;
  label?: string;
}>();

defineEmits<{ select: [index: number] }>();

function boxStyle(box: AiGradingBox) {
  return {
    left: box.x * 100 + "%",
    top: box.y * 100 + "%",
    width: box.w * 100 + "%",
    height: box.h * 100 + "%",
  };
}
</script>

<template>
  <figure v-for="(img, imgIndex) in images" :key="img.id" class="answer-figure">
    <div class="answer-figure-box">
      <img
        :src="img.url"
        :alt="`${label || '答案'} · 第 ${imgIndex + 1} 张`"
        :width="img.width"
        :height="img.height"
        loading="lazy"
        decoding="async"
      />
      <button
        v-for="p in points.filter((p) => p.box.image === imgIndex)"
        :id="'answer-box-' + p.index"
        :key="p.index"
        type="button"
        class="answer-box-hit"
        :class="{
          'is-hit': p.hit,
          'is-miss': !p.hit,
          'is-active': p.index === activeIndex,
        }"
        :style="boxStyle(p.box)"
        :aria-label="`定位到得分点 ${p.index + 1}`"
        @click="$emit('select', p.index)"
      ></button>
    </div>
    <figcaption v-if="images.length > 1" class="muted small-text">
      {{ imgIndex + 1 }} / {{ images.length }}
    </figcaption>
  </figure>
</template>
