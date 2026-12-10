const translations = {
  en: {
    appTitle: "Daily AI News",
    eyebrow: "Agent workspace",
    healthChecking: "Checking model...",
    healthConfigured: "Model configured",
    healthNeedsKey: "OPENAI_API_KEY required",
    healthUnavailable: "API unavailable",
    subscriptions: "Subscriptions",
    new: "New",
    profile: "Profile",
    unsaved: "Unsaved",
    saved: "Saved",
    name: "Name",
    namePlaceholder: "Ada Lovelace",
    email: "Email",
    emailPlaceholder: "ada@example.com",
    dailyTime: "Daily time",
    timezone: "Timezone",
    delivery: "Delivery",
    deliveryNone: "Save only",
    deliveryEmail: "Email",
    deliveryWebhook: "Webhook",
    deliveryBoth: "Email + webhook",
    webhookUrl: "Webhook URL",
    webhookPlaceholder: "https://example.com/hook",
    topics: "Topics",
    topicsPlaceholder: "LLM agents, robotics, open source",
    keywords: "Keywords",
    keywordsPlaceholder: "OpenAI, DeepMind, inference cost",
    commaSeparated: "Comma separated",
    scheduleEnabled: "Daily schedule enabled",
    saveProfile: "Save profile",
    runNow: "Run now",
    delete: "Delete",
    refresh: "Refresh",
    briefings: "Briefings",
    selectBriefing: "Select a saved briefing to inspect its content and tool trace.",
    noProfiles: "No profiles yet.",
    noRuns: "No runs yet.",
    noBriefings: "No briefings yet. Run the agent to create one.",
    active: "active",
    paused: "paused",
    generating: "Generating...",
    runningText: "The agent is selecting tools and building this briefing.",
    savingText: "The briefing is saved and delivery is being finalized.",
    sources: "Sources",
    toolTrace: "Tool trace ({count} calls)",
    profileUpdated: "Profile updated.",
    profileCreated: "Profile created.",
    runQueued: "Agent run queued...",
    confirmDelete: "Delete this subscription and its briefing history?",
    unknownTime: "Unknown time",
    requestFailed: "Request failed ({status})",
    modelMissing: "The model API key is not configured. Set OPENAI_API_KEY in .env and restart the app.",
    networkError: "Cannot connect to the model API. Check the network, OPENAI_BASE_URL, and proxy settings.",
    authError: "Model authentication failed. Check OPENAI_API_KEY and the model endpoint.",
    rateLimitError: "The model API rate limit was reached. Try again later or change the model.",
    runFailed: "The run failed.",
    statusRunning: "running",
    statusSaved: "finalizing",
    statusCompleted: "completed",
    statusFailed: "failed",
  },
  zh: {
    appTitle: "每日 AI 新闻",
    eyebrow: "Agent 工作台",
    healthChecking: "正在检查模型...",
    healthConfigured: "模型已配置",
    healthNeedsKey: "需要配置 OPENAI_API_KEY",
    healthUnavailable: "API 不可用",
    subscriptions: "订阅",
    new: "新建",
    profile: "订阅资料",
    unsaved: "未保存",
    saved: "已保存",
    name: "姓名",
    namePlaceholder: "示例：张三",
    email: "邮箱",
    emailPlaceholder: "name@example.com",
    dailyTime: "每日推送时间",
    timezone: "时区",
    delivery: "推送方式",
    deliveryNone: "仅保存",
    deliveryEmail: "邮件",
    deliveryWebhook: "Webhook",
    deliveryBoth: "邮件 + Webhook",
    webhookUrl: "Webhook 地址",
    webhookPlaceholder: "https://example.com/hook",
    topics: "关注话题",
    topicsPlaceholder: "大模型 Agent、机器人、开源",
    keywords: "关键词",
    keywordsPlaceholder: "OpenAI、DeepMind、推理成本",
    commaSeparated: "使用逗号分隔",
    scheduleEnabled: "启用每日定时任务",
    saveProfile: "保存订阅",
    runNow: "立即运行",
    delete: "删除",
    refresh: "刷新",
    briefings: "历史简报",
    selectBriefing: "选择一份简报，查看文章内容和工具调用记录。",
    noProfiles: "还没有订阅。",
    noRuns: "还没有运行记录。",
    noBriefings: "还没有简报，运行一次 Agent 即可生成。",
    active: "已启用",
    paused: "已暂停",
    generating: "正在生成...",
    runningText: "Agent 正在选择工具并生成简报。",
    savingText: "简报已保存，正在完成推送。",
    sources: "来源",
    toolTrace: "工具调用记录（{count} 次）",
    profileUpdated: "订阅已更新。",
    profileCreated: "订阅已创建。",
    runQueued: "Agent 任务已提交...",
    confirmDelete: "确认删除该订阅及其全部简报吗？",
    unknownTime: "时间未知",
    requestFailed: "请求失败（{status}）",
    modelMissing: "模型 API Key 未配置。请在 .env 中设置 OPENAI_API_KEY 后重启应用。",
    networkError: "无法连接模型 API。请检查网络、OPENAI_BASE_URL 和代理设置。",
    authError: "模型认证失败。请检查 OPENAI_API_KEY 和模型接口地址。",
    rateLimitError: "模型 API 已达到限流，请稍后重试或更换模型。",
    runFailed: "运行失败。",
    statusRunning: "运行中",
    statusSaved: "正在推送",
    statusCompleted: "已完成",
    statusFailed: "失败",
  },
};

const i18n = (() => {
  let language = localStorage.getItem("language") || (navigator.language.startsWith("zh") ? "zh" : "en");

  function t(key, values = {}) {
    const template = translations[language]?.[key] ?? translations.en[key] ?? key;
    return Object.entries(values).reduce(
      (text, [name, value]) => text.replaceAll(`{${name}}`, String(value)),
      template,
    );
  }

  function applyStatic() {
    document.documentElement.lang = language === "zh" ? "zh-CN" : "en";
    document.title = t("appTitle");
    document.querySelectorAll("[data-i18n]").forEach((element) => {
      element.textContent = t(element.dataset.i18n);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((element) => {
      element.placeholder = t(element.dataset.i18nPlaceholder);
    });
    document.querySelectorAll(".language-button").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.language === language));
    });
  }

  function setLanguage(nextLanguage) {
    language = nextLanguage === "zh" ? "zh" : "en";
    localStorage.setItem("language", language);
    applyStatic();
    window.dispatchEvent(new CustomEvent("languagechange", { detail: { language } }));
  }

  function statusLabel(status) {
    if (status === "saved") return t("statusSaved");
    if (status === "completed") return t("statusCompleted");
    if (status === "failed") return t("statusFailed");
    return t("statusRunning");
  }

  function localizeError(error) {
    const message = error?.message || String(error);
    const normalized = message.toLowerCase();
    if (normalized.includes("api key") && (normalized.includes("not configured") || normalized.includes("missing"))) {
      return t("modelMissing");
    }
    if (
      normalized.includes("authentication") ||
      normalized.includes("model_auth_failed") ||
      normalized.includes("incorrect api key") ||
      normalized.includes("401")
    ) {
      return t("authError");
    }
    if (
      normalized.includes("connection") ||
      normalized.includes("connecterror") ||
      normalized.includes("timeout")
    ) {
      return t("networkError");
    }
    if (normalized.includes("rate limit") || normalized.includes("429")) return t("rateLimitError");
    return message;
  }

  return {
    applyStatic,
    getLanguage: () => language,
    localizeError,
    setLanguage,
    statusLabel,
    t,
  };
})();

window.i18n = i18n;
document.querySelectorAll(".language-button").forEach((button) => {
  button.addEventListener("click", () => i18n.setLanguage(button.dataset.language));
});
i18n.applyStatic();
