"use strict";

const state = {
  authenticated: false,
  activeView: "overview",
  activeProfile: "default",
  taskFilter: "",
  assetFilter: "all",
  pollTimer: null,
};

const views = {
  overview: { title: "创作总览", kicker: "WORKSPACE" },
  create: { title: "创建生成任务", kicker: "NEW GENERATION" },
  queue: { title: "任务队列", kicker: "TASK OPERATIONS" },
  library: { title: "素材库", kicker: "ASSET LIBRARY" },
  settings: { title: "运行设置", kicker: "RUNTIME & SECURITY" },
};

const statusLabels = {
  pending: "等待中",
  processing: "执行中",
  completed: "已完成",
  failed: "失败",
};

const modelOptions = {
  image: [
    ["nano2", "Nano Banana 2"],
    ["nano-pro", "Nano Banana Pro"],
    ["image4", "Imagen 4"],
  ],
  video: [
    ["veo-fast", "Veo 3.1 Fast"],
    ["veo-lite", "Veo 3.1 Lite"],
    ["veo-quality", "Veo 3.1 Quality"],
    ["omni-flash", "Veo Omni Flash"],
  ],
};

const aspectOptions = {
  image: ["9:16", "16:9", "1:1", "4:3", "3:4"],
  video: ["9:16", "16:9", "1:1"],
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  svg.setAttribute("aria-hidden", "true");
  return svg;
}

function errorMessage(body, fallback) {
  if (typeof body?.detail === "string") return body.detail;
  if (Array.isArray(body?.detail) && body.detail.length) {
    return body.detail.map((item) => item.msg || "输入不符合要求").join("；");
  }
  return fallback;
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const response = await fetch(path, { ...options, headers, credentials: "same-origin" });
  if (response.status === 204) return null;
  const contentType = response.headers.get("content-type") || "";
  const body = contentType.includes("application/json") ? await response.json() : null;
  if (!response.ok) {
    if (response.status === 401 && !path.endsWith("/auth/login")) showLogin();
    const error = new Error(errorMessage(body, `请求失败（${response.status}）`));
    error.status = response.status;
    throw error;
  }
  return body;
}

function setButtonLoading(button, loading, label) {
  const text = $("span", button);
  if (!button.dataset.defaultLabel && text) button.dataset.defaultLabel = text.textContent;
  button.disabled = loading;
  if (text) text.textContent = loading ? label : button.dataset.defaultLabel;
  button.classList.toggle("is-loading", loading);
}

function showToast(title, detail, type = "success") {
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.append(icon(type === "success" ? "check" : "alert"));
  const copy = document.createElement("div");
  const strong = document.createElement("strong");
  strong.textContent = title;
  const small = document.createElement("small");
  small.textContent = detail;
  copy.append(strong, small);
  toast.append(copy);
  $("#toast-region").append(toast);
  window.setTimeout(() => toast.remove(), 4200);
}

function showLogin() {
  state.authenticated = false;
  $("#login-screen").hidden = false;
  $("#studio-shell").hidden = true;
  if (state.pollTimer) window.clearInterval(state.pollTimer);
  state.pollTimer = null;
  window.setTimeout(() => $("#admin-password")?.focus(), 30);
}

function showStudio() {
  state.authenticated = true;
  $("#login-screen").hidden = true;
  $("#studio-shell").hidden = false;
  navigate(location.hash.slice(1) || "overview", false);
  refreshAll();
  if (state.pollTimer) window.clearInterval(state.pollTimer);
  state.pollTimer = window.setInterval(() => {
    if (document.visibilityState === "visible" && state.authenticated) refreshLiveData();
  }, 5000);
}

function navigate(view, updateHash = true) {
  if (!views[view]) view = "overview";
  state.activeView = view;
  $$('[data-panel]').forEach((panel) => { panel.hidden = panel.dataset.panel !== view; });
  $$('[data-view]').forEach((button) => button.classList.toggle("is-active", button.dataset.view === view));
  $("#page-title").textContent = views[view].title;
  $("#page-kicker").textContent = views[view].kicker;
  if (updateHash) history.replaceState(null, "", `#${view}`);
  $("#main-content").focus({ preventScroll: true });
  if (view === "queue") loadTasks();
  if (view === "library") loadAssets();
  if (view === "settings") loadHealth();
}

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).format(date);
}

function promptFromTask(task) {
  return task.payload?.prompt || task.error?.detail || "未命名任务";
}

function taskKindIcon(task) {
  return task.task_type?.includes("2v") ? "film" : "image";
}

function statusBadge(status) {
  const badge = document.createElement("span");
  badge.className = `status-badge ${status}`;
  badge.textContent = statusLabels[status] || status;
  return badge;
}

function assetPreview(asset, compact = false) {
  const preview = document.createElement("div");
  preview.className = compact ? "asset-mini" : "asset-preview";
  if (asset.file_url && asset.kind === "image") {
    const img = document.createElement("img");
    img.src = asset.file_url;
    img.alt = asset.prompt ? `生成图像：${asset.prompt}` : "生成图像";
    img.loading = "lazy";
    img.decoding = "async";
    preview.append(img);
  } else if (asset.file_url && asset.kind === "video" && !compact) {
    const video = document.createElement("video");
    video.src = asset.file_url;
    video.preload = "metadata";
    video.controls = true;
    video.playsInline = true;
    video.setAttribute("aria-label", asset.prompt ? `生成视频：${asset.prompt}` : "生成视频");
    preview.append(video);
  } else {
    const fallback = document.createElement("div");
    fallback.className = "asset-fallback";
    fallback.append(icon(asset.kind === "video" ? "film" : "image"));
    preview.append(fallback);
  }
  if (compact) {
    const label = document.createElement("span");
    label.className = "asset-mini-label";
    label.textContent = asset.kind === "video" ? "VIDEO" : "IMAGE";
    preview.append(label);
  } else {
    const type = document.createElement("span");
    type.className = "asset-type";
    type.append(icon(asset.kind === "video" ? "film" : "image"));
    type.append(asset.kind === "video" ? "VIDEO" : "IMAGE");
    preview.append(type);
  }
  return preview;
}

function renderRecentAssets(assets) {
  const root = $("#recent-assets");
  root.replaceChildren();
  if (!assets.length) {
    const empty = document.createElement("p");
    empty.className = "panel-copy";
    empty.textContent = "完成生成后，最近素材会显示在这里。";
    root.append(empty);
    return;
  }
  assets.slice(0, 3).forEach((asset) => root.append(assetPreview(asset, true)));
}

function renderRecentTasks(tasks) {
  const root = $("#recent-tasks");
  root.replaceChildren();
  if (!tasks.length) {
    const empty = document.createElement("p");
    empty.className = "panel-copy";
    empty.textContent = "暂无任务动态。";
    root.append(empty);
    return;
  }
  tasks.slice(0, 4).forEach((task) => {
    const row = document.createElement("div");
    row.className = "compact-task";
    const kind = document.createElement("span");
    kind.className = "task-kind-icon";
    kind.append(icon(taskKindIcon(task)));
    const copy = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = promptFromTask(task);
    const meta = document.createElement("small");
    meta.textContent = `${task.task_type.toUpperCase()} · ${formatDate(task.updated_at)}`;
    copy.append(title, meta);
    row.append(kind, copy, statusBadge(task.status));
    root.append(row);
  });
}

async function loadDashboard() {
  const data = await api("/api/v1/dashboard");
  state.activeProfile = data.active_profile;
  $("#stat-images").textContent = data.counts.images.toLocaleString("zh-CN");
  $("#stat-videos").textContent = data.counts.videos.toLocaleString("zh-CN");
  $("#stat-pending").textContent = data.counts.pending.toLocaleString("zh-CN");
  $("#stat-processing").textContent = data.counts.processing.toLocaleString("zh-CN");
  const queueCount = data.counts.pending + data.counts.processing;
  const badge = $("#queue-badge");
  badge.textContent = String(queueCount);
  badge.hidden = queueCount === 0;
  ["#sidebar-profile", "#workflow-profile", "#settings-profile"].forEach((selector) => {
    const element = $(selector);
    if (element) element.textContent = selector === "#workflow-profile" ? `Profile: ${data.active_profile}` : data.active_profile;
  });
  renderRecentAssets(data.recent_assets);
  renderRecentTasks(data.recent_tasks);
}

function renderTasks(tasks) {
  const body = $("#task-table-body");
  const empty = $("#task-empty");
  body.replaceChildren();
  empty.hidden = tasks.length !== 0;
  $(".table-scroll").hidden = tasks.length === 0;
  tasks.forEach((task) => {
    const row = document.createElement("tr");
    const primaryCell = document.createElement("td");
    const primary = document.createElement("div");
    primary.className = "task-primary";
    const title = document.createElement("strong");
    title.textContent = promptFromTask(task);
    const code = document.createElement("code");
    code.textContent = task.task_id;
    primary.append(title, code);
    primaryCell.append(primary);
    const kind = document.createElement("td");
    kind.textContent = task.task_type.toUpperCase();
    const statusCell = document.createElement("td");
    statusCell.append(statusBadge(task.status));
    const updated = document.createElement("td");
    updated.textContent = formatDate(task.updated_at);
    const action = document.createElement("td");
    if (task.status === "pending") {
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.className = "table-action";
      cancel.textContent = "取消";
      cancel.addEventListener("click", () => cancelTask(task.task_id));
      action.append(cancel);
    }
    row.append(primaryCell, kind, statusCell, updated, action);
    body.append(row);
  });
}

async function loadTasks() {
  const query = state.taskFilter ? `?status=${encodeURIComponent(state.taskFilter)}` : "";
  try {
    const data = await api(`/api/v1/tasks${query}`);
    renderTasks(data.items);
  } catch (error) {
    if (error.status !== 401) showToast("任务读取失败", error.message, "error");
  }
}

async function cancelTask(taskId) {
  if (!window.confirm("确认取消这个等待中的任务？已开始执行的任务不会被中断。")) return;
  try {
    await api(`/api/v1/tasks/${encodeURIComponent(taskId)}`, { method: "DELETE" });
    showToast("任务已取消", "该任务不会进入生成流程。", "success");
    await Promise.all([loadTasks(), loadDashboard()]);
  } catch (error) {
    showToast("无法取消任务", error.message, "error");
  }
}

function renderAssets(assets) {
  const root = $("#asset-grid");
  const empty = $("#asset-empty");
  root.replaceChildren();
  root.hidden = assets.length === 0;
  empty.hidden = assets.length !== 0;
  assets.forEach((asset) => {
    const card = document.createElement("article");
    card.className = "asset-card";
    card.append(assetPreview(asset));
    const info = document.createElement("div");
    info.className = "asset-info";
    const title = document.createElement("strong");
    title.textContent = asset.prompt || "未记录提示词";
    const footer = document.createElement("div");
    footer.className = "asset-info-footer";
    const model = document.createElement("span");
    model.textContent = asset.model || "DEFAULT";
    const meta = document.createElement("span");
    meta.textContent = `${asset.aspect || "—"} · ${formatDate(asset.created_at)}`;
    footer.append(model, meta);
    info.append(title, footer);
    card.append(info);
    root.append(card);
  });
}

async function loadAssets() {
  try {
    const data = await api(`/api/v1/assets?kind=${encodeURIComponent(state.assetFilter)}`);
    renderAssets(data.items);
  } catch (error) {
    if (error.status !== 401) showToast("素材读取失败", error.message, "error");
  }
}

async function loadHealth() {
  const status = $("#runtime-status");
  try {
    const health = await api("/api/v1/health");
    status.className = "runtime-status is-ready";
    status.lastChild.textContent = "服务正常";
    $("#settings-db").textContent = health.database === "ready" ? "已就绪" : health.database;
    $("#settings-profile").textContent = health.profile;
  } catch (error) {
    status.className = "runtime-status is-error";
    status.lastChild.textContent = "服务异常";
    $("#settings-db").textContent = "不可用";
    if (error.status !== 401) showToast("服务检查失败", error.message, "error");
  }
}

async function refreshLiveData() {
  const work = [loadDashboard()];
  if (state.activeView === "queue") work.push(loadTasks());
  if (state.activeView === "library") work.push(loadAssets());
  await Promise.allSettled(work);
}

async function refreshAll() {
  const button = $("#refresh-button");
  button.classList.add("is-spinning");
  await Promise.allSettled([loadDashboard(), loadHealth()]);
  if (state.activeView === "queue") await loadTasks();
  if (state.activeView === "library") await loadAssets();
  window.setTimeout(() => button.classList.remove("is-spinning"), 220);
}

function fillSelect(select, options) {
  select.replaceChildren();
  options.forEach(([value, label]) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    select.append(option);
  });
}

function updateGenerationFields() {
  const kind = $('input[name="kind"]:checked').value;
  fillSelect($("#model"), modelOptions[kind]);
  fillSelect($("#aspect"), aspectOptions[kind].map((value) => [value, value]));
  $("#duration-field").hidden = kind !== "video";
}

async function submitGeneration(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = $("#generation-error");
  const button = $("#generation-submit");
  error.hidden = true;
  if (!form.reportValidity()) return;
  const data = new FormData(form);
  const kind = data.get("kind");
  const payload = {
    kind,
    prompt: data.get("prompt"),
    model: data.get("model"),
    aspect: data.get("aspect"),
    count: Number(data.get("count")),
  };
  const seed = data.get("seed");
  const projectId = data.get("project_id");
  if (seed !== "") payload.seed = Number(seed);
  if (projectId) payload.project_id = projectId;
  if (kind === "video") payload.duration = Number(data.get("duration"));
  setButtonLoading(button, true, "正在加入队列…");
  try {
    const result = await api("/api/v1/generate", { method: "POST", body: JSON.stringify(payload) });
    showToast("任务已加入队列", `任务 ${result.task_id.slice(-8)} 正在等待执行。`, "success");
    form.reset();
    $("#prompt-count").textContent = "0 / 4000";
    updateGenerationFields();
    await loadDashboard();
    navigate("queue");
  } catch (requestError) {
    error.textContent = requestError.message;
    error.hidden = false;
  } finally {
    setButtonLoading(button, false, "");
  }
}

function bindEvents() {
  $("#toggle-password").addEventListener("click", (event) => {
    const button = event.currentTarget;
    const input = $("#admin-password");
    const visible = input.type === "text";
    input.type = visible ? "password" : "text";
    button.setAttribute("aria-pressed", String(!visible));
    button.setAttribute("aria-label", visible ? "显示密码" : "隐藏密码");
  });

  $("#login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = $("#login-submit");
    const error = $("#login-error");
    error.hidden = true;
    setButtonLoading(button, true, "正在验证…");
    try {
      await api("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ password: $("#admin-password").value }),
      });
      $("#admin-password").value = "";
      showStudio();
    } catch (requestError) {
      error.textContent = requestError.message;
      error.hidden = false;
      $("#admin-password").focus();
    } finally {
      setButtonLoading(button, false, "");
    }
  });

  $("#logout-button").addEventListener("click", async () => {
    try { await api("/api/v1/auth/logout", { method: "POST" }); } finally { showLogin(); }
  });
  $("#refresh-button").addEventListener("click", refreshAll);
  $$('[data-view]').forEach((button) => button.addEventListener("click", () => navigate(button.dataset.view)));
  $$('[data-go]').forEach((button) => button.addEventListener("click", () => navigate(button.dataset.go)));
  $$('[data-task-filter]').forEach((button) => button.addEventListener("click", () => {
    $$('[data-task-filter]').forEach((item) => item.classList.toggle("is-active", item === button));
    state.taskFilter = button.dataset.taskFilter;
    loadTasks();
  }));
  $$('[data-asset-filter]').forEach((button) => button.addEventListener("click", () => {
    $$('[data-asset-filter]').forEach((item) => item.classList.toggle("is-active", item === button));
    state.assetFilter = button.dataset.assetFilter;
    loadAssets();
  }));
  $$('input[name="kind"]').forEach((input) => input.addEventListener("change", updateGenerationFields));
  $("#prompt").addEventListener("input", (event) => { $("#prompt-count").textContent = `${event.target.value.length} / 4000`; });
  $("#generation-form").addEventListener("submit", submitGeneration);
  window.addEventListener("hashchange", () => state.authenticated && navigate(location.hash.slice(1), false));
}

async function init() {
  bindEvents();
  updateGenerationFields();
  try {
    const auth = await api("/api/v1/auth/status");
    if (auth.authenticated) showStudio(); else showLogin();
  } catch (error) {
    showLogin();
    $("#login-error").textContent = error.message;
    $("#login-error").hidden = false;
  }
}

document.addEventListener("DOMContentLoaded", init);
