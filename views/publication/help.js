const bridge = window.AstrBotPluginView;
const EDITOR_VERSION = "v1.9.3";
const get = id => document.getElementById(id);
const publicationTab = get("tab-publication");
const helpTab = get("tab-help");
const form = get("help-editor");
const provider = get("help-provider");
const modelTimeout = get("help-model-timeout");
const title = get("help-title");
const listTrigger = get("help-list-trigger");
const pageTrigger = get("help-page-trigger");
const previewSelect = get("help-preview-selection");
const draftSelect = get("help-draft-selection");
const displayName = get("help-display-name");
const usageText = get("help-usage-text");
const usageScope = get("help-usage-scope");
const usageEditor = get("help-usage-editor");
const generate = get("help-generate");
const generateLocal = get("help-generate-local");
const publish = get("help-publish");
const fields = [provider, modelTimeout, title, listTrigger, pageTrigger];
const kindNames = {plugin: "简介", command: "聊天命令", command_group: "命令组", tool: "模型工具", manual: "补充能力"};
const helpSections = [
  ["聊天命令", ["command", "command_group"]],
  ["模型工具", ["tool"]],
  ["补充能力", ["manual"]],
];

let data = null;
let notes = {};
let names = {};
let listenerCandidates = Object.create(null);
let usageDraft = Object.create(null);
let dirty = false;
let busy = false;

function message(text, tone = "") {
  get("help-message").textContent = text;
  get("help-message").dataset.tone = tone;
}

function option(value, label) {
  const node = document.createElement("option");
  node.value = value;
  node.textContent = label;
  return node;
}

function labelFor(entry) {
  if (entry.invocation === "registered_tool") return "模型工具";
  if (entry.invocation === "chat_command") return "聊天命令";
  return kindNames[entry.kind] || "能力";
}

function description(entry) {
  const text = notes[entry.id]?.trim() || entry.description;
  return data.description_limit == null ? text : Array.from(text).slice(0, data.description_limit).join("");
}

function groupName(group) {
  const name = Object.hasOwn(names, group.source) ? names[group.source] : "";
  return name.trim() || group.display_name;
}

function renderGroupOptions() {
  const edit = draftSelect.value;
  const preview = previewSelect.value;
  const options = data.groups.map((group, index) => {
    const name = groupName(group);
    const count = listenerCandidates[group.source]?.length;
    return option(String(index), count ? name + "（" + count + " 个候选触发词）" : name);
  });
  draftSelect.replaceChildren(...options);
  previewSelect.replaceChildren(option("list", "功能总表"), ...options.map(node => node.cloneNode(true)));
  if (edit !== "" && data.groups[Number(edit)]) draftSelect.value = edit;
  previewSelect.value = preview === "list" || (preview !== "" && data.groups[Number(preview)]) ? preview : "list";
}

function triggerWords(field) {
  return field.value.split(/[\r\n,，、]+/u).map(word => word.trim().replace(/\s+/gu, " ")).filter(Boolean);
}

function renderPreview() {
  const groups = data.groups;
  const listWords = triggerWords(listTrigger);
  const helpWords = triggerWords(pageTrigger);
  const listWord = listWords[0] || "功能列表";
  const shared = helpWords.find(word => word.toLowerCase() === listWord.toLowerCase());
  const helpWord = shared || helpWords[0] || "功能帮助";
  const listPage = shared ? "第2页" : "2";
  get("help-example").textContent = "聊天触发示例：" + listWord + "　｜　" + helpWord + " 1　｜　" + listWord + " " + listPage;
  if (!groups.length) {
    get("help-preview").textContent = "当前公开目录为空。请先保存公开范围。";
    return;
  }
  let lines;
  if (previewSelect.value === "list") {
    lines = [title.value || "功能列表", ""];
    for (const [i, group] of groups.entries()) {
      lines.push((i + 1) + ". " + groupName(group));
    }
    lines.push("", "查看帮助：" + helpWord + " <编号或功能名>",
      "翻页：" + listWord + (shared ? " 第<页码>页" : " <页码>"));
  } else {
    const index = Number(previewSelect.value);
    const group = groups[index];
    const body = group.entries.filter(entry => entry.kind === "plugin").map(description).filter(Boolean);
    for (const [section, kinds] of helpSections) {
      const entries = group.entries.filter(entry => kinds.includes(entry.kind));
      if (!entries.length) continue;
      if (body.length) body.push("");
      body.push(section);
      for (const entry of entries) {
        const note = description(entry);
        body.push("• " + entry.name + (note ? " — " + note : ""));
      }
    }
    const usage = usageDraft[group.source];
    const usageLines = usage?.text.split("\n").map(line => line.trim()).filter(Boolean) || [];
    if (usageLines.length) {
      if (body.length) body.push("");
      const formatUsage = line => {
        const split = line.indexOf(" — ");
        return split < 0 || data.description_limit == null ? line
          : line.slice(0, split + 3) + Array.from(line.slice(split + 3)).slice(0, data.description_limit).join("");
      };
      body.push(usage.scope === "group" ? "群聊用法" : "使用示例", ...usageLines.map(line => "• " + formatUsage(line)));
    }
    if (!body.length) body.push("暂无帮助说明。");
    if (group.entries.some(entry => entry.invocation === "chat_command")) {
      body.push("", "发送命令时按当前会话规则添加唤醒前缀。");
    }
    lines = [groupName(group) + " · 指令帮助", "", ...body];
    lines.push("", "翻页：" + helpWord + " " + (index + 1) + " <页码>");
  }
  get("help-preview").textContent = lines.join("\n");
}

function renderEditor() {
  const group = data.groups[Number(draftSelect.value)];
  displayName.value = group && Object.hasOwn(names, group.source) ? names[group.source] : "";
  displayName.placeholder = group?.display_name || "";
  displayName.disabled = busy || !group;
  const canEditUsage = group?.entries.some(entry => entry.kind === "plugin");
  usageEditor.hidden = !canEditUsage;
  const usage = canEditUsage && usageDraft[group.source];
  usageText.value = usage?.text || "";
  usageScope.value = usage?.scope || "group";
  const candidates = canEditUsage && listenerCandidates[group.source];
  get("help-listener-candidates").hidden = !candidates?.length;
  const candidateList = get("help-listener-list");
  candidateList.replaceChildren(...(candidates || []).map(candidate => {
    const row = document.createElement("li");
    row.textContent = [candidate.text, candidate.match, candidate.condition].filter(Boolean).join(" · ");
    const add = document.createElement("button");
    add.type = "button";
    add.textContent = "加入用法";
    add.disabled = busy;
    add.addEventListener("click", () => {
      const lines = usageText.value.split("\n").map(line => line.trim()).filter(Boolean);
      if (lines.some(line => line.split(" — ", 1)[0] === candidate.text)) return;
      if (candidate.scope === "group" || !lines.length) usageScope.value = candidate.scope;
      const caveat = candidate.match === "默认前缀示例" ? "实际前缀以插件设置为准。"
        : candidate.condition ? "可用性以本群设置为准。" : "";
      const note = [candidate.description, caveat].filter(Boolean).join(" ");
      lines.push(candidate.text + (note ? " — " + note : ""));
      usageText.value = lines.join("\n");
      updateUsage();
    });
    row.append(add);
    return row;
  }));
  const entries = get("help-draft-entries");
  const content = document.createDocumentFragment();
  for (const entry of group?.entries || []) {
    const label = document.createElement("label");
    label.className = "help-entry";
    const heading = document.createElement("span");
    heading.textContent = entry.kind === "plugin" ? "简介"
      : ["command", "command_group"].includes(entry.kind) ? entry.name : labelFor(entry) + " · " + entry.name;
    const input = document.createElement("textarea");
    input.className = "help-note";
    input.rows = 2;
    input.maxLength = 240;
    input.value = notes[entry.id] || "";
    input.placeholder = entry.description;
    input.disabled = busy;
    input.addEventListener("input", () => {
      notes[entry.id] = input.value;
      dirty = true;
      renderPreview();
    });
    label.append(heading, input);
    content.append(label);
  }
  entries.replaceChildren(content);
}

function updateUsage() {
  const group = data?.groups[Number(draftSelect.value)];
  if (!group?.entries.some(entry => entry.kind === "plugin")) return;
  if (usageText.value.trim()) usageDraft[group.source] = {scope: usageScope.value, text: usageText.value};
  else delete usageDraft[group.source];
  dirty = true;
  renderPreview();
}

function setBusy(active) {
  busy = active;
  for (const field of [...fields, draftSelect, previewSelect, usageScope, get("help-refresh"), get("help-retry")]) {
    field.disabled = active;
  }
  displayName.disabled = active || !data?.groups.length;
  for (const input of form.querySelectorAll("textarea, #help-listener-list button")) input.disabled = active;
  generate.disabled = active || !provider.value || !data?.groups.length;
  generateLocal.disabled = active || !data?.groups.length;
  publish.disabled = active || !data?.groups.length;
}

function applySnapshot(snapshot, {keepCandidates = false} = {}) {
  const previousSource = data?.groups[Number(draftSelect.value)]?.source;
  data = snapshot;
  if (!keepCandidates) listenerCandidates = Object.create(null);
  usageDraft = Object.assign(Object.create(null), data.draft.usage_notes);
  get("help-version").textContent = "编辑器 " + EDITOR_VERSION + " · 后端 " + (data.version || "未知");
  const ids = new Set(data.groups.flatMap(group => group.entries.map(entry => entry.id)));
  notes = Object.fromEntries(Object.entries(data.draft.descriptions).filter(([id]) => ids.has(id)));
  const sources = new Set(data.groups.map(group => group.source));
  names = Object.fromEntries(Object.entries(data.draft.labels ?? {}).filter(([source]) => sources.has(source)));
  const selected = data.draft.provider_id;
  provider.replaceChildren(option("", "请选择模型"));
  for (const model of data.providers) {
    provider.append(option(model.id, model.model ? model.model + " · " + model.id : model.id));
  }
  if (selected && !data.providers.some(model => model.id === selected)) {
    const unavailable = option(selected, selected + "（当前不可用）");
    unavailable.disabled = true;
    provider.append(unavailable);
  }
  provider.value = selected;
  modelTimeout.value = String(data.draft.model_timeout_seconds ?? 50);
  title.value = data.draft.title;
  listTrigger.value = data.draft.list_triggers.join("\n");
  pageTrigger.value = data.draft.help_triggers.join("\n");
  renderGroupOptions();
  const previousIndex = data.groups.findIndex(group => group.source === previousSource);
  if (previousIndex >= 0) draftSelect.value = String(previousIndex);
  previewSelect.value = "list";
  form.hidden = false;
  get("help-retry").hidden = true;
  dirty = false;
  renderEditor();
  renderPreview();
}

async function load() {
  if (busy) return;
  setBusy(true);
  message("正在读取已发布内容和公开目录…");
  try {
    await bridge.ready();
    applySnapshot(await bridge.apiGet("help"));
    if (data.version !== EDITOR_VERSION) {
      message("编辑器与插件后端版本不同，请关闭并重新打开插件页面。", "error");
    } else {
      message(data.draft.published ? "已发布。下方修改保存后生效。" : "尚未发布。可先生成或编辑草稿。");
    }
  } catch (error) {
    message(error.message || "读取帮助配置失败。", "error");
    get("help-retry").hidden = Boolean(data);
  } finally {
    setBusy(false);
  }
}

function changeTab(showHelp) {
  publicationTab.setAttribute("aria-selected", String(!showHelp));
  helpTab.setAttribute("aria-selected", String(showHelp));
  get("panel-publication").hidden = showHelp;
  get("publication-actions").hidden = showHelp;
  get("panel-help").hidden = !showHelp;
  if (showHelp && !dirty) load();
}

publicationTab.addEventListener("click", () => changeTab(false));
helpTab.addEventListener("click", () => changeTab(true));
get("help-retry").addEventListener("click", load);
get("help-refresh").addEventListener("click", () => {
  if (!dirty || window.confirm("重新读取会放弃未发布的编辑，继续吗？")) load();
});
for (const field of fields) {
  field.addEventListener("input", () => {
    dirty = true;
    renderPreview();
    setBusy(false);
  });
}
displayName.addEventListener("input", () => {
  const group = data.groups[Number(draftSelect.value)];
  if (!group) return;
  names[group.source] = displayName.value;
  dirty = true;
  renderGroupOptions();
  renderPreview();
});
usageText.addEventListener("input", updateUsage);
usageScope.addEventListener("change", updateUsage);
previewSelect.addEventListener("change", renderPreview);
draftSelect.addEventListener("change", () => {
  previewSelect.value = draftSelect.value;
  renderEditor();
  renderPreview();
});

async function generateBatch(payload) {
  const {ticket} = await bridge.apiPost("help/generate", {...payload, defer: true});
  if (!ticket) throw new Error("没有收到生成任务编号，请重新打开插件页面。");
  while (true) {
    const batch = await bridge.apiPost("help/generate", {ticket});
    if (!batch.pending) return batch.result;
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
}

async function generateDraft(initialStrategy) {
  const local = initialStrategy === "local";
  if (busy || !data?.groups.length || (!local && !provider.value)) return;
  if (!local && !modelTimeout.reportValidity()) return;
  const providerId = local ? "" : provider.value;
  const timeout = local ? {} : {model_timeout_seconds: Number(modelTimeout.value)};
  const button = local ? generateLocal : generate;
  const previous = button.textContent;
  let strategy = initialStrategy;
  let offset = 0;
  let generated = 0;
  let renamed = 0;
  let localRows = 0;
  let modelIssue = "";
  const foundCandidates = Object.create(null);
  setBusy(true);
  button.textContent = "正在生成中…";
  button.setAttribute("aria-busy", "true");
  message(local ? "正在整理本地资料…" : "正在用所选模型生成草稿，每批最长 " + timeout.model_timeout_seconds + " 秒…");
  try {
    while (offset !== null) {
      const result = await generateBatch({
        revision: data.revision, provider_id: providerId, offset, strategy, ...timeout,
      });
      if (result.mode !== "model") localRows += result.processed - offset;
      if (result.mode === "model_error") modelIssue = "模型调用失败";
      if (result.mode === "timeout" && !modelIssue) modelIssue = "模型响应超时";
      for (const [id, note] of Object.entries(result.descriptions)) {
        if (result.mode !== "model" && notes[id]?.trim()) continue;
        notes[id] = note;
        generated++;
      }
      Object.assign(names, result.labels);
      Object.assign(foundCandidates, result.listener_candidates);
      listenerCandidates = foundCandidates;
      renamed += Object.keys(result.labels).length;
      dirty ||= generated > 0 || renamed > 0;
      offset = result.next_offset;
      strategy = result.next_strategy;
      renderGroupOptions();
      renderEditor();
      renderPreview();
      const progress = strategy === "local" ? "正在整理本地资料，"
        : result.mode === "timeout" ? "本批超时，下一批将减少条目，" : "";
      message(progress + "已处理 " + result.processed + "/" + result.total + " 条能力…");
    }
    const candidateGroups = Object.values(listenerCandidates).filter(rows => rows.length);
    const candidateCount = candidateGroups.reduce((sum, rows) => sum + rows.length, 0);
    const outcome = generated || renamed ? "新增或更新 " + renamed + " 个功能名和 " + generated + " 条说明。"
      : "现有草稿已保留。";
    const fallback = modelIssue ? modelIssue + "，" + localRows + " 项改用本地资料。"
      : localRows ? "已检查 " + localRows + " 项的本地资料。" : "";
    const candidates = candidateCount
      ? " 在 " + candidateGroups.length + " 个插件中找到 " + candidateCount + " 个候选触发词，已在下拉列表中标记。"
      : "";
    message(fallback + outcome + candidates + " 请预览后发布。", "success");
  } catch (error) {
    message(error.message || "生成失败。已生成的草稿仍保留。", "error");
  } finally {
    button.textContent = previous;
    button.setAttribute("aria-busy", "false");
    setBusy(false);
  }
}

generate.addEventListener("click", () => generateDraft("model"));
generateLocal.addEventListener("click", () => generateDraft("local"));

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (busy || !data?.groups.length) return;
  setBusy(true);
  message("正在发布帮助…");
  try {
    applySnapshot(await bridge.apiPost("help", {
      revision: data.revision,
      draft: {
        title: title.value, provider_id: provider.value, model_timeout_seconds: Number(modelTimeout.value),
        list_triggers: triggerWords(listTrigger),
        help_triggers: triggerWords(pageTrigger), descriptions: notes, usage_notes: usageDraft,
        labels: Object.fromEntries(Object.entries(names).map(([source, name]) => [source, name.trim()])),
      },
    }), {keepCandidates: true});
    message("帮助已发布，聊天触发词已生效。", "success");
  } catch (error) {
    message(error.message || "发布失败，草稿仍保留。", "error");
  } finally {
    setBusy(false);
  }
});
