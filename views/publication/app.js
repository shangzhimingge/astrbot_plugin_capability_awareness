import {
  automaticRules,
  canEdit,
  choice,
  setAutomatic,
  setChoices,
} from "./rules.js";

const bridge = window.AstrBotPluginView;
const byId = id => document.getElementById(id);
const form = byId("configuration");
const table = byId("plugins");
const save = byId("save");
const refresh = byId("refresh");
const kinds = Object.keys(automaticRules);
const automaticAll = byId("automatic-all");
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
    let value = input.type === "checkbox" ? input.checked : input.valueAsNumber;
    if (key === "max_capabilities" && input.value === "") value = null;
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
  const selection = choice(rules, kind, plugin);
  input.checked = selection === "all";
  input.indeterminate = selection === "partial";
  input.disabled = busy || !canEdit(kind, plugin);
  if (kind === "plugin" && plugin.intro_fixed) input.title = "本插件的简介由目录内置";
  if (kind === "plugin" && plugin.intro_restricted) input.title = "管理类简介仅供管理员查看";
  if (selection === "partial") input.title = "已公开部分条目";
  cell.append(input);
}

function renderTable(restoreFocus = "") {
  if (!snapshot) return;
  const visible = filteredPlugins();
  const allPicked = snapshot.plugins.filter(plugin => choice(rules, "plugin", plugin) === "all").length;
  const autoCount = kinds.filter(kind => rules.has(automaticRules[kind])).length;
  automaticAll.checked = autoCount === kinds.length;
  automaticAll.indeterminate = autoCount > 0 && autoCount < kinds.length;
  automaticAll.disabled = busy;
  for (const kind of kinds) {
    const automatic = byId("automatic-" + kind);
    automatic.checked = rules.has(automaticRules[kind]);
    automatic.disabled = busy;

    const editable = visible.filter(plugin => canEdit(kind, plugin));
    const selections = editable.map(plugin => choice(rules, kind, plugin));
    const select = byId("select-" + kind);
    select.checked = selections.length > 0 && selections.every(value => value === "all");
    select.indeterminate = !select.checked && selections.some(value => value !== "none");
    select.disabled = busy || !selections.length;
  }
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
    else input.value = value ?? "";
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
automaticAll.addEventListener("change", () => {
  for (const kind of kinds) setAutomatic(rules, kind, snapshot.plugins, automaticAll.checked);
  renderTable();
  updateSave();
});
for (const kind of kinds) {
  const automatic = byId("automatic-" + kind);
  automatic.addEventListener("change", () => {
    setAutomatic(rules, kind, snapshot.plugins, automatic.checked);
    renderTable();
    updateSave();
  });
  const select = byId("select-" + kind);
  select.addEventListener("change", () => {
    setChoices(rules, kind, snapshot.plugins, filteredPlugins(), select.checked);
    renderTable();
    updateSave();
  });
}
table.addEventListener("change", event => {
  const input = event.target;
  const plugin = snapshot.plugins.find(row => row.name === input.dataset.plugin);
  if (!plugin) return;
  setChoices(rules, input.dataset.kind, snapshot.plugins, [plugin], input.checked);
  renderTable(input.id);
  updateSave();
});

load();
