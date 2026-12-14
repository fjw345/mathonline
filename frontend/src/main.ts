import { createApp } from "vue";
import { createRouter, createWebHistory } from "vue-router";
import App from "./App.vue";
import Library from "./views/Library.vue";
import Problem from "./views/Problem.vue";
import Auth from "./views/Auth.vue";
import Learning from "./views/Learning.vue";
import Admin from "./views/Admin.vue";
import { initTheme } from "./theme";
import "./styles/theme.css";
import "./styles/pages.css";
import "./styles/motion.css";
import "./styles/english.css";
import "./styles/survival.css";
initTheme();
const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", component: Library },
    { path: "/problems/:id", component: Problem },
    { path: "/english", component: () => import("./views/English.vue") },
    {
      path: "/english/:id",
      component: () => import("./views/EnglishSection.vue"),
    },
    { path: "/practice", component: Problem },
    { path: "/daily", component: Problem },
    { path: "/mock", component: () => import("./views/Mock.vue") },
    { path: "/mock/:id", component: () => import("./views/MockPaper.vue") },
    { path: "/survival", component: () => import("./views/Survival.vue") },
    {
      path: "/survival/runs/:id",
      component: () => import("./views/SurvivalRun.vue"),
    },
    { path: "/forum", component: () => import("./views/Forum.vue") },
    { path: "/auth", component: Auth },
    { path: "/me", component: Learning },
    { path: "/mailbox", component: () => import("./views/Mailbox.vue") },
    { path: "/invites", component: () => import("./views/Invites.vue") },
    { path: "/admin", component: Admin },
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
  scrollBehavior: () => ({ top: 0 }),
});
createApp(App).use(router).mount("#app");
