<script setup lang="ts">
import { nextTick, ref, watch } from "vue";
import { confirmState, settleConfirm } from "../ui";

const dialog = ref<HTMLDialogElement>();
const confirmButton = ref<HTMLButtonElement>();

watch(
  () => confirmState.open,
  async (open) => {
    if (open) {
      dialog.value?.showModal();
      await nextTick();
      confirmButton.value?.focus();
    } else if (dialog.value?.open) {
      dialog.value.close();
    }
  },
);

function backdrop(event: MouseEvent) {
  if (event.target === dialog.value) settleConfirm(false);
}
</script>

<template>
  <dialog
    ref="dialog"
    class="modal"
    aria-labelledby="confirm-title"
    @cancel.prevent="settleConfirm(false)"
    @close="settleConfirm(false)"
    @click="backdrop"
  >
    <div class="modal-panel">
      <h2 id="confirm-title" class="modal-title">
        {{ confirmState.title }}
      </h2>
      <p v-if="confirmState.body" class="modal-body">
        {{ confirmState.body }}
      </p>
      <div class="modal-actions">
        <button
          type="button"
          class="btn btn-secondary"
          @click="settleConfirm(false)"
        >
          {{ confirmState.cancelLabel }}
        </button>
        <button
          ref="confirmButton"
          type="button"
          class="btn"
          :class="confirmState.danger ? 'btn-danger' : 'btn-primary'"
          @click="settleConfirm(true)"
        >
          {{ confirmState.confirmLabel }}
        </button>
      </div>
    </div>
  </dialog>
</template>
