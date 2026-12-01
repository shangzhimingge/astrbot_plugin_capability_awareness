import {
  automaticRule,
  canEditIntro,
  groupSelection,
  introSelected,
  materializePluginRules,
  setGroup,
  setIntroductions,
} from "./rules.js";

const bridge = window.AstrBotPluginView;
const byId = id => document.getElementById(id);
const form = byId("configuration");
const table = byId("plugins");
const save = byId("save");
const refresh = byId("refresh");
const automatic = byId("automatic");
const selectVisible = byId("select-visible");
const search = byId("search");
const statusFilter = byId("status-filter");
let snapshot = null;
let rules = new Set();
let busy = false;

function showMessage(text, tone = "") {
  const message = byId("message");
  message.textContent = text;
  message.dataset.tone = tone;
}

function draftChanges() {
  if (!snapshot) return {};
  const patch = {};
  for (const [key, original] of Object.entries(snapshot.settings)) {
    if (key === "public_entries") continue;
    const input = form.elements.namedItem(key);
    if (!input) continue;
    const value = input.type === "checkbox" ? input.checked : input.valueAsNumber;
    if (value !== original) patch[key] = value;
  }
  const selected = [...rules].sort();
  const originalRules = [...snapshot.settings.public_entries].sort();
  if (JSON.stringify(selected) !== JSON.stringify(originalRules)) patch.public_entries = selected;
  return patch;
}

function updateSave() {
  const dirty = Object.keys(draftChanges()).length > 0;
  save.disabled = busy || !dirty;
  save.textContent = busy ? "请稍候…" : "保存配置";
}

function filteredPlugins() {
  const keyword = search.value.trim().toLocaleLowerCase();
  return snapshot.plugins.filter(plugin => {
    const matches = [plugin.label, plugin.name].some(value => value.toLocaleLowerCase().includes(keyword));
    return matches && (statusFilter.value === "all" || plugin.active === (statusFilter.value === "active"));
  });
}

function makeCell(row, classes = "") {
  const cell = row.insertCell();
  cell.className = classes;
  return cell;
}

function makeChoice(row, plugin, index, kind, label) {
  const cell = makeCell(row, "choices");
  const input = document.createElement("input");
  input.type = "checkbox";
  input.id = "choice-" + index + "-" + kind;
  input.dataset.kind = kind;
  input.dataset.plugin = plugin.name;
  input.setAttribute("aria-label", plugin.label + " · 公开" + label);
  if (kind === "plugin") {
    input.checked = introSelected(rules, plugin);
    input.disabled = busy || !canEditIntro(plugin);
    if (plugin.intro_fixed) input.title = "本插件的简介由目录内置";
    if (plugin.intro_restricted) input.title = "管理类简介仅供管理员查看";
  } else {
    const selection = groupSelection(rules, kind, plugin.name);
    input.checked = selection === "all";
    input.indeterminate = selection === "partial";
    input.disabled = busy;
    if (selection === "partial") input.title = "已公开部分条目";
  }
  cell.append(input);
}

function renderTable(restoreFocus = "") {
  if (!snapshot) return;
  const visible = filteredPlugins();
  const editable = visible.filter(canEditIntro);
  const allPicked = snapshot.plugins.filter(row => introSelected(rules, row)).length;
  const picked = editable.filter(row => introSelected(rules, row)).length;
  selectVisible.checked = editable.length > 0 && picked === editable.length;
  selectVisible.indeterminate = picked > 0 && picked < editable.length;
  selectVisible.disabled = busy || !editable.length;
  automatic.checked = rules.has(automaticRule);
  automatic.disabled = busy;
  byId("summary").textContent = "已发现 " + snapshot.plugins.length + " 个插件 · 已选 " + allPicked + " 个简介";
  byId("row-count").textContent = "显示 " + visible.length + " 个插件";
  const empty = byId("empty");
  empty.hidden = visible.length > 0;
  empty.textContent = snapshot.plugins.length ? "没有符合当前筛选条件的插件。" : "暂未读取到已安装的插件。";

  const rows = document.createDocumentFragment();
  for (const [index, plugin] of visible.entries()) {
    const row = document.createElement("tr");
    const nameCell = makeCell(row, "plugin-name");
    nameCell.textContent = plugin.label;
    const subtitle = document.createElement("span");
    subtitle.className = "plugin-id";
    subtitle.textContent = [plugin.name, plugin.version, plugin.reserved ? "内置" : ""].filter(Boolean).join(" · ");
    nameCell.append(subtitle);
    const state = document.createElement("span");
    state.className = "state " + (plugin.active ? "on" : "off");
    state.textContent = plugin.active ? "已启用" : "已停用";
    makeCell(row).append(state);
    makeChoice(row, plugin, index, "plugin", "简介");
    makeChoice(row, plugin, index, "tool", "工具");
    makeChoice(row, plugin, index, "command", "命令");
    rows.append(row);
  }
  table.replaceChildren(rows);
  if (restoreFocus) byId(restoreFocus)?.focus({ preventScroll: true });
}

function applySnapshot(data) {
  snapshot = data;
  rules = new Set(snapshot.settings.public_entries);
  for (const [key, value] of Object.entries(snapshot.settings)) {
    const input = form.elements.namedItem(key);
    if (!input) continue;
    if (input.type === "checkbox") input.checked = value;
    else input.value = value;
  }
  form.hidden = false;
  renderTable();
  updateSave();
}

function setBusy(value) {
  busy = value;
  refresh.disabled = value;
  for (const input of form.querySelectorAll("[name]")) input.disabled = value;
  renderTable();
  updateSave();
}

async function load() {
  if (busy) return;
  if (!bridge) {
    showMessage("请从 AstrBot WebUI 的插件详情打开此页面。", "error");
    return;
  }
  setBusy(true);
  showMessage("正在读取插件和配置…");
  try {
    await bridge.ready();
    applySnapshot(await bridge.apiGet("publication"));
    showMessage("");
  } catch (error) {
    showMessage(error.message || "读取失败，请点击重新读取。", "error");
  } finally {
    setBusy(false);
  }
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (busy || !snapshot) return;
  const changes = draftChanges();
  if (!Object.keys(changes).length) return;
  setBusy(true);
  showMessage("正在保存配置…");
  try {
    applySnapshot(await bridge.apiPost("publication", { revision: snapshot.revision, changes }));
    showMessage("配置已保存，新的公开范围已生效。", "success");
  } catch (error) {
    showMessage(error.message || "保存失败，当前勾选仍保留。", "error");
  } finally {
    setBusy(false);
  }
});

refresh.addEventListener("click", () => {
  if (Object.keys(draftChanges()).length && !window.confirm("重新读取会放弃未保存的修改，继续吗？")) return;
  load();
});
search.addEventListener("input", () => renderTable());
statusFilter.addEventListener("change", () => renderTable());
form.addEventListener("input", updateSave);
automatic.addEventListener("change", () => {
  if (automatic.checked) rules.add(automaticRule);
  else materializePluginRules(rules, snapshot.plugins);
  renderTable();
  updateSave();
});
selectVisible.addEventListener("change", () => {
  setIntroductions(rules, snapshot.plugins, filteredPlugins(), selectVisible.checked);
  renderTable();
  updateSave();
});
table.addEventListener("change", event => {
  const input = event.target;
  const plugin = snapshot.plugins.find(row => row.name === input.dataset.plugin);
  if (!plugin) return;
  if (input.dataset.kind === "plugin") {
    setIntroductions(rules, snapshot.plugins, [plugin], input.checked);
  } else {
    setGroup(rules, input.dataset.kind, plugin.name, input.checked);
  }
  renderTable(input.id);
  updateSave();
});

load();
