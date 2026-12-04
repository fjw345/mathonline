import { reactive } from "vue";

export interface ConfirmOptions {
  title: string;
  body?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
}

interface ConfirmState extends ConfirmOptions {
  open: boolean;
  settled: boolean;
  resolve?: (value: boolean) => void;
}

export const confirmState = reactive<ConfirmState>({
  open: false,
  settled: true,
  title: "",
});

/** Styled replacement for window.confirm; the dialog lives in App.vue. */
export function askConfirm(options: ConfirmOptions) {
  if (confirmState.open && confirmState.resolve) confirmState.resolve(false);
  return new Promise<boolean>((resolve) => {
    confirmState.title = options.title;
    confirmState.body = options.body || "";
    confirmState.confirmLabel = options.confirmLabel || "确认";
    confirmState.cancelLabel = options.cancelLabel || "取消";
    confirmState.danger = !!options.danger;
    confirmState.resolve = resolve;
    confirmState.settled = false;
    confirmState.open = true;
  });
}

export function settleConfirm(value: boolean) {
  if (confirmState.settled) return;
  confirmState.settled = true;
  confirmState.open = false;
  const resolve = confirmState.resolve;
  confirmState.resolve = undefined;
  resolve?.(value);
}
