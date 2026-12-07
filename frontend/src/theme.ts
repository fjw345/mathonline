import { ref } from "vue";

export type ThemeMode = "light" | "dark";

const STORAGE_KEY = "mathonline_theme";

function detectInitialTheme(): ThemeMode {
  if (typeof document !== "undefined") {
    const preset = document.documentElement.dataset.theme;
    if (preset === "dark" || preset === "light") return preset;
  }
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === "dark" || saved === "light") return saved;
  } catch {
    // ignore storage errors
  }
  if (
    typeof window !== "undefined" &&
    window.matchMedia &&
    window.matchMedia("(prefers-color-scheme: dark)").matches
  ) {
    return "dark";
  }
  return "light";
}

export const theme = ref<ThemeMode>("light");

function applyTheme(mode: ThemeMode) {
  theme.value = mode;
  if (typeof document === "undefined") return;
  document.documentElement.dataset.theme = mode;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) {
    meta.setAttribute("content", mode === "dark" ? "#0b1120" : "#f7faff");
  }
}

export function initTheme() {
  applyTheme(detectInitialTheme());
}

export function setTheme(mode: ThemeMode) {
  applyTheme(mode);
  try {
    window.localStorage.setItem(STORAGE_KEY, mode);
  } catch {
    // ignore storage errors
  }
}

export function toggleTheme() {
  setTheme(theme.value === "dark" ? "light" : "dark");
}
