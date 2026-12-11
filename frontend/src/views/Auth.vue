<script setup lang="ts">
import { computed, ref, onMounted, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowRight } from "lucide-vue-next";
import { write, state, loadMe, toast } from "../api";

const route = useRoute(),
  router = useRouter();
const mode = ref(route.query.mode === "recovery" ? "recovery" : "login");
const email = ref(""),
  password = ref(""),
  nickname = ref(""),
  busy = ref(false),
  error = ref(""),
  message = ref(""),
  visible = ref(false);

const copy = computed(() => {
  switch (mode.value) {
    case "register":
      return {
        title: "注册",
        sub: "建立练习档案；做对当前版本题目后可以发布题解。",
        action: "注册",
      };
    case "reset":
      return {
        title: "找回密码",
        sub: "填写注册邮箱；本地版不会发送重置邮件。",
        action: "发送重置邮件",
      };
    case "recovery":
      return {
        title: "设置新密码",
        sub: "输入新密码后回到我的学习。",
        action: "设置新密码",
      };
    default:
      return {
        title: "登录",
        sub: "回到你的练习记录、错题与草稿。",
        action: "登录",
      };
  }
});

watch(mode, () => {
  error.value = "";
  message.value = "";
  visible.value = false;
});

onMounted(async () => {
  const params = new URLSearchParams(location.hash.slice(1));
  if (params.get("access_token")) {
    try {
      const data = await write("/auth/session", {
        access_token: params.get("access_token"),
        refresh_token: params.get("refresh_token"),
      });
      state.user = data.user;
      history.replaceState(null, "", location.pathname + location.search);
      if (params.get("type") === "recovery") mode.value = "recovery";
      else {
        await loadMe();
        router.replace("/me");
      }
    } catch (e) {
      error.value = (e as Error).message;
    }
  }
});

async function submit() {
  busy.value = true;
  error.value = "";
  message.value = "";
  try {
    if (mode.value === "reset") {
      await write("/auth/reset", { email: email.value });
      message.value = "如果邮箱已注册，重置邮件将发送到该邮箱。";
    } else if (mode.value === "recovery") {
      await write("/auth/password", { password: password.value }, "PATCH");
      toast("密码已更新");
      router.replace("/me");
    } else {
      const data = await write(
        "/auth/" + (mode.value === "register" ? "register" : "login"),
        {
          email: email.value,
          password: password.value,
          nickname: nickname.value || "同学",
        },
      );
      if (data.verification_required) {
        message.value =
          "请查收验证邮件。如果邮箱已验证，可直接登录或重置密码。";
        return;
      }
      state.user = data.user;
      await loadMe();
      const dest = String(route.query.next || "/me");
      router.replace(
        dest.startsWith("/") && !dest.startsWith("//") ? dest : "/me",
      );
    }
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="auth">
    <section class="auth-visual" aria-labelledby="authHeadline">
      <div class="auth-mark">
        <img
          class="brand-mark"
          src="/favicon.svg"
          alt=""
          aria-hidden="true"
        /><span>嗟，来算</span>
      </div>
      <h1 id="authHeadline" class="auth-title">
        把每一道题，<br />变成<em>可复用的证据</em>。
      </h1>
      <p class="auth-lead">
        练习、模拟与错题共用一套记录；提交作答后才解锁参考答案。
      </p>
      <div class="auth-spec">
        <div>
          <span>题库范围</span><strong>北交期末 · CMC 非数 · 考研</strong>
        </div>
        <div><span>评分方式</span><strong>选择自动 / 其余按需</strong></div>
        <div>
          <span>数据位置</span
          ><strong>{{
            state.health.mode === "local" ? "保存在本机" : "云端同步"
          }}</strong>
        </div>
      </div>
    </section>

    <section class="auth-panel" aria-label="账号认证">
      <div class="auth-form">
        <div class="auth-tabs" role="tablist" aria-label="登录或注册">
          <button
            type="button"
            class="auth-tab"
            :class="{ 'is-active': mode === 'login' || mode === 'reset' }"
            @click="mode = 'login'"
          >
            登录
          </button>
          <button
            type="button"
            class="auth-tab"
            :class="{ 'is-active': mode === 'register' }"
            @click="mode = 'register'"
          >
            注册
          </button>
        </div>
        <h2>{{ copy.title }}</h2>
        <p>{{ copy.sub }}</p>

        <form novalidate @submit.prevent="submit">
          <div class="auth-fields">
            <label v-if="mode !== 'recovery'" class="field"
              >邮箱<input
                v-model.trim="email"
                class="input"
                type="email"
                required
                autocomplete="email"
                placeholder="you@example.com"
            /></label>
            <label v-if="mode === 'register'" class="field"
              >昵称<input
                v-model.trim="nickname"
                class="input"
                maxlength="30"
                required
                autocomplete="nickname"
                placeholder="默认「同学」"
            /></label>
            <label v-if="mode !== 'reset'" class="field">
              密码
              <span class="pw-wrap">
                <input
                  v-model="password"
                  class="input"
                  aria-label="密码"
                  :type="visible ? 'text' : 'password'"
                  :minlength="mode === 'login' ? 1 : 8"
                  maxlength="128"
                  required
                  :autocomplete="
                    mode === 'login' ? 'current-password' : 'new-password'
                  "
                  placeholder="至少 8 位"
                />
                <button
                  type="button"
                  class="pw-toggle"
                  :aria-pressed="visible"
                  :aria-label="visible ? '隐藏密码' : '显示密码'"
                  @click="visible = !visible"
                >
                  {{ visible ? "隐藏" : "显示" }}
                </button>
              </span>
            </label>
          </div>
          <p v-if="error" class="form-error" role="alert">{{ error }}</p>
          <p v-if="message" class="form-success" role="status">
            {{ message }}
          </p>
          <button
            class="btn btn-primary btn-block btn-lg auth-submit"
            :disabled="busy"
          >
            {{ busy ? "处理中…" : copy.action }}
            <ArrowRight v-if="!busy" :size="17" />
          </button>
        </form>

        <div class="auth-links">
          <button v-if="mode !== 'login'" type="button" @click="mode = 'login'">
            返回登录
          </button>
          <button v-if="mode === 'login'" type="button" @click="mode = 'reset'">
            忘记密码
          </button>
          <button
            v-if="mode === 'login'"
            type="button"
            @click="mode = 'register'"
          >
            没有账号？注册
          </button>
          <button
            v-if="mode === 'register'"
            type="button"
            @click="mode = 'login'"
          >
            已有账号？登录
          </button>
        </div>

        <p v-if="state.health.mode === 'local'" class="local-note">
          本地版不发送验证或重置邮件，首个注册账号为管理员。<br />
          <RouterLink to="/">已登录？直接进入题库 →</RouterLink>
        </p>
        <p v-else class="local-note">
          <RouterLink to="/">已登录？直接进入题库 →</RouterLink>
        </p>
      </div>
    </section>
  </div>
</template>
