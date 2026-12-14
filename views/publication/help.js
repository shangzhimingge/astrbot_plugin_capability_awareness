import {cancelCommandDrag, startCommandDrag} from "./command-drag.js?v=1.15.0";
import {buildCommandView, commandId, commandKinds, displayCommand, moveItem, orderedGroups, previewCommand} from "./command-layout.js?v=1.15.0";
import {createModelPicker} from "./model-picker.js?v=1.15.0";

const bridge = window.AstrBotPluginView;
const EDITOR_VERSION = "v1.15.0";
const get = id => document.getElementById(id);
const publicationTab = get("tab-publication");
const helpTab = get("tab-help");
const form = get("help-editor");
const provider = createModelPicker(() => {
  dirty = true;
  setBusy(false);
});
const modelTimeout = get("help-model-timeout");
const title = get("help-title");
const requirePrefix = get("help-require-prefix");
const imageOutput = get("help-image-output");
const listTrigger = get("help-list-trigger");
const pageTrigger = get("help-page-trigger");
const groupPanel = get("help-group-order");
const groupRows = get("help-group-rows");
const previewSelect = get("help-preview-selection");
const draftSelect = get("help-draft-selection");
const displayName = get("help-display-name");
const usageText = get("help-usage-text");
const usageScope = get("help-usage-scope");
const usageEditor = get("help-usage-editor");
const generate = get("help-generate");
const generateLocal = get("help-generate-local");
const generatePlugin = get("help-generate-plugin");
const publish = get("help-publish");
const fields = [modelTimeout, title, imageOutput, requirePrefix, listTrigger, pageTrigger];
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

let configured = Object.create(null);
let deleted = new Set();
let layout = Object.create(null);
let groupOrder = [];

function commandView(group, preview = false) {
  return buildCommandView(group, {
    rows: configured[group.source], saved: layout[group.source], deleted,
    usage: preview ? usageDraft[group.source]?.text || "" : undefined,
  });
}

function visibleEntries(group) {
  const other = group.entries.filter(entry => !commandKinds.has(entry.kind));
  return [...other, ...commandView(group, true).roots.map(previewCommand)];
}

function refreshCommands(source, rows) {
  const previous = new Map((configured[source] || []).map(row => [row.text, row]));
  configured[source] = rows.map(row => {
    const prior = previous.get(row.text);
    return prior?.target === row.target && prior?.description ? {...row, description: prior.description} : {...row};
  });
  const live = new Set(rows.map(row => row.text));
  if (layout[source]) {
    layout[source] = layout[source].filter(item => !item.id.startsWith("configured:") || live.has(item.id.split(":")[2]));
  }
  for (const name of previous.keys()) {
    if (!live.has(name)) deleted.delete(commandId(source, name));
  }
}

function candidatesFor(source) {
  const automatic = new Set((configured[source] || []).map(row => row.text));
  return (listenerCandidates[source] || []).filter(row => !automatic.has(row.text));
}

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

function visibleGroup(group) {
  return group.entries.some(entry => !commandKinds.has(entry.kind)) || commandView(group, true).roots.length > 0;
}

function renderGroupOptions() {
  const edit = draftSelect.value;
  const preview = previewSelect.value;
  const all = orderedGroups(data.groups, groupOrder);
  const visible = all.filter(visibleGroup);
  const indices = new Map(data.groups.map((group, index) => [group, String(index)]));
  const numbers = new Map(visible.map((group, index) => [group, index + 1]));
  const options = all.map(group => {
    const prefix = numbers.has(group) ? numbers.get(group) + ". " : "（已隐藏）";
    const name = prefix + groupName(group);
    const count = candidatesFor(group.source).length;
    const auto = commandView(group).roots.flatMap(entry => [entry, ...entry.aliases]).filter(entry => entry.row).length;
    const counts = [auto && auto + " 条配置/别名", count && count + " 个候选"].filter(Boolean);
    return option(indices.get(group), counts.length ? name + "（" + counts.join("，") + "）" : name);
  });
  draftSelect.replaceChildren(...options);
  previewSelect.replaceChildren(option("list", "功能总表"), ...options.map(node => node.cloneNode(true)));
  if (edit !== "" && data.groups[Number(edit)]) draftSelect.value = edit;
  previewSelect.value = preview === "list" || (preview !== "" && data.groups[Number(preview)]) ? preview : "list";
  get("help-group-count").textContent = visible.length + " 项";
  groupPanel.hidden = !visible.length;
  if (groupPanel.open) renderGroupOrder(all, visible);
}

function renderGroupOrder(all, visible) {
  cancelCommandDrag();
  groupRows.replaceChildren(...visible.map((group, position) => {
    const row = document.createElement("li");
    row.className = "command-heading";
    row.dataset.sortId = group.source;
    const heading = document.createElement("span");
    heading.textContent = (position + 1) + ". " + groupName(group);
    const actions = sortControls(row, heading, groupRows, visible, position, "功能 " + groupName(group),
      "拖拽调整功能顺序", (to, action) => {
        moveItem(all, visible, position, to);
        groupOrder = all.map(item => item.source);
        dirty = true;
        renderGroupOptions();
        renderPreview();
        focusMoved(groupRows.children[to], action);
      });
    row.append(actions);
    return row;
  }));
}

groupPanel.addEventListener("toggle", () => {
  cancelCommandDrag();
  if (!groupPanel.open || !data) return;
  previewSelect.value = "list";
  renderGroupOptions();
  renderPreview();
});

function triggerWords(field) {
  return field.value.split(/[\r\n,，、]+/u).map(word => word.trim().replace(/\s+/gu, " ")).filter(Boolean);
}

function renderPreview() {
  const groups = orderedGroups(data.groups, groupOrder).filter(visibleGroup);
  const listWords = triggerWords(listTrigger);
  const helpWords = triggerWords(pageTrigger);
  const prefix = requirePrefix.checked ? "/" : "";
  const trigger = listWords[0] || "功能列表";
  const shared = helpWords.find(word => word.toLowerCase() === trigger.toLowerCase());
  const listWord = prefix + trigger;
  const helpWord = prefix + (shared || helpWords[0] || "功能帮助");
  const listPage = shared ? "第2页" : "2";
  get("help-example").textContent = (prefix ? "群聊示例（假设前缀为 /）：" : "聊天触发示例：") + listWord + "　｜　" + helpWord + " 1　｜　" + listWord + " " + listPage;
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
    const group = data.groups[Number(previewSelect.value)];
    const index = groups.indexOf(group);
    if (index < 0) {
      get("help-preview").textContent = "全部指令已删除，该插件不再出现在帮助列表中。";
      return;
    }
    const visible = visibleEntries(group);
    const body = visible.filter(entry => entry.kind === "plugin").map(description).filter(Boolean);
    for (const [section, kinds] of helpSections) {
      const entries = visible.filter(entry => kinds.includes(entry.kind));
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
    if (visible.some(entry => entry.invocation === "chat_command")) {
      body.push("", "发送命令时按当前会话规则添加唤醒前缀。");
    }
    lines = [groupName(group) + " · 指令帮助", "", ...body];
    lines.push("", "翻页：" + helpWord + " " + (index + 1) + " <页码>");
  }
  get("help-preview").textContent = lines.join("\n");
}

function renderEditor() {
  cancelCommandDrag();
  const group = data.groups[Number(draftSelect.value)];
  displayName.value = group && Object.hasOwn(names, group.source) ? names[group.source] : "";
  displayName.placeholder = group?.display_name || "";
  displayName.disabled = busy || !group;
  const canEditUsage = group?.entries.some(entry => entry.kind === "plugin");
  usageEditor.hidden = !canEditUsage;
  const usage = canEditUsage && usageDraft[group.source];
  usageText.value = usage?.text || "";
  usageScope.value = usage?.scope || "group";
  const candidates = canEditUsage && candidatesFor(group.source);
  get("help-listener-candidates").hidden = !candidates?.length;
  const candidateList = get("help-listener-list");
  candidateList.replaceChildren(...(candidates || []).map(candidate => {
    const row = document.createElement("li");
    const details = document.createElement("div");
    const variants = candidate.variants;
    let picker;
    if (variants?.length > 1) {
      picker = document.createElement("select");
      picker.setAttribute("aria-label", candidate.text + " 的前缀写法");
      picker.replaceChildren(...variants.map(text => option(text, text)));
      picker.disabled = busy;
      details.append(picker);
    } else {
      const word = document.createElement("strong");
      word.textContent = candidate.text;
      details.append(word);
    }
    const hint = document.createElement("small");
    hint.textContent = [candidate.match, candidate.description, candidate.condition].filter(Boolean).join(" · ");
    details.append(hint);
    row.append(details);
    const add = document.createElement("button");
    add.type = "button";
    add.textContent = "加入用法";
    add.disabled = busy;
    add.addEventListener("click", () => {
      const lines = usageText.value.split("\n").map(line => line.trim()).filter(Boolean);
      const text = picker?.value || candidate.text;
      if (lines.some(line => line.split(" — ", 1)[0] === text)) {
        message("已加入该用法：" + text);
        return;
      }
      const caveat = candidate.match === "默认前缀示例" ? "实际前缀以插件设置为准。"
        : candidate.condition ? "可用性以本群设置为准。" : "";
      const note = [candidate.description, caveat].filter(Boolean).join(" ");
      const line = text + (note ? " — " + note : "");
      lines.push(line);
      const next = lines.join("\n");
      if (lines.length > 20 || Array.from(line).length > 240 || Array.from(next).length > 2400) {
        message("补充用法最多 20 行，每行 240 字，合计 2400 字。请精简后再加入。", "error");
        return;
      }
      if (candidate.scope === "group" || lines.length === 1) usageScope.value = candidate.scope;
      usageText.value = next;
      message("已加入用法草稿：" + text + "。请核对展示范围后再发布。", "success");
      updateUsage();
    });
    row.append(add);
    return row;
  }));
  renderUsageRows();
  const entries = get("help-draft-entries");
  const content = document.createDocumentFragment();
  const removed = [];
  if (group) {
    const view = commandView(group);
    for (const entry of view.all) {
      if (!deleted.has(entry.id)) continue;
      const name = entry.row ? (entry.row.target ? "别名" : "配置触发词") + " · " + entry.name : entry.name;
      removed.push(actionButton("恢复 " + name, () => toggleCommand(group, entry, false)));
    }
    const targets = view.roots.filter(entry => !entry.row);
    const parents = new Set(view.all.filter(entry => !entry.row && entry.merge).map(entry => entry.merge));
    for (const entry of view.roots) {
      content.append(commandCard(group, view.all, entry, view.roots, targets, parents));
      for (const alias of entry.aliases) {
        content.append(commandCard(group, view.all, alias, entry.aliases, targets, parents));
      }
    }
    for (const entry of group.entries) {
      if (commandKinds.has(entry.kind)) continue;
      const card = document.createElement("div");
      card.className = "help-entry";
      const name = entry.kind === "plugin" ? "简介" : labelFor(entry) + " · " + entry.name;
      card.append(name, noteField(entry, name));
      content.append(card);
    }
  }
  entries.replaceChildren(content);
  get("help-removed").hidden = !removed.length;
  get("help-removed-title").textContent = "已从帮助删除（" + removed.length + "）";
  get("help-removed-list").replaceChildren(...removed);
}

function previewEdit() {
  dirty = true;
  previewSelect.value = draftSelect.value;
  renderPreview();
}

function noteField(entry, name) {
  const input = document.createElement("textarea");
  input.className = "help-note";
  input.setAttribute("aria-label", name + "的说明");
  input.rows = 2;
  input.maxLength = 240;
  input.value = entry.row ? entry.row.description : notes[entry.id] || "";
  input.placeholder = entry.row ? "可填写用法说明" : entry.description;
  input.disabled = busy;
  input.addEventListener("input", () => {
    if (entry.row) entry.row.description = input.value;
    else notes[entry.id] = input.value;
    previewEdit();
  });
  return input;
}

function focusMoved(row, action) {
  const control = row?.querySelector(action ? '[data-move="' + action + '"]:enabled' : "select");
  (control || row?.querySelector("button:enabled"))?.focus({preventScroll: true});
  row?.scrollIntoView({block: "nearest"});
}

function sortControls(header, heading, list, siblings, position, labelName, hint, move) {
  const caption = document.createElement("div");
  caption.className = "command-caption";
  if (siblings.length > 1) {
    const grip = document.createElement("span");
    grip.className = "command-grip";
    grip.setAttribute("aria-hidden", "true");
    grip.title = hint;
    grip.addEventListener("pointerdown", event => {
      if (busy) return;
      const item = siblings[position];
      const name = list === groupRows ? groupName(item) : displayCommand(item);
      startCommandDrag(event, list, siblings, position, name, to => move(to, "拖拽"));
    });
    caption.append(grip);
  }
  caption.append(heading);
  header.append(caption);

  const actions = document.createElement("div");
  actions.className = "command-buttons";
  const destinations = [["置顶", 0], ["上移", position - 1], ["下移", position + 1], ["置底", siblings.length - 1]];
  for (const [label, to] of destinations) {
    const button = actionButton(label, () => move(to, label));
    button.dataset.move = label;
    button.setAttribute("aria-label", label + " " + labelName);
    if (!siblings[to] || to === position) {
      button.dataset.locked = "true";
      button.disabled = true;
    }
    actions.append(button);
  }
  return actions;
}

function commandCard(group, all, entry, siblings, targets, parents) {
  const card = document.createElement("div");
  card.className = entry.merge ? "help-entry merged-command" : "help-entry";
  card.dataset.command = entry.id;
  card.dataset.sortId = entry.id;
  const header = document.createElement("div");
  header.className = "command-heading";
  const heading = document.createElement("span");
  const kind = entry.row ? (entry.row.target ? "别名" : "配置触发词") : labelFor(entry);
  heading.textContent = kind + " · " + entry.name + (entry.row?.scope === "group" ? "（仅群聊）" : "");

  function save(rebuild, action) {
    layout[group.source] = all.map(item => item.settings);
    previewEdit();
    if (!rebuild) return;
    renderEditor();
    const moved = get("help-draft-entries").querySelector('[data-command="' + CSS.escape(entry.id) + '"]');
    focusMoved(moved, action);
  }

  const position = siblings.indexOf(entry);
  const actions = sortControls(header, heading, get("help-draft-entries"), siblings, position, entry.name,
    entry.merge ? "拖拽调整同组别名顺序" : "拖拽调整指令顺序", (to, action) => {
      moveItem(all, siblings, position, to);
      save(true, action);
    });
  const remove = actionButton("删除", () => toggleCommand(group, entry, true));
  remove.className = "delete-action";
  remove.setAttribute("aria-label", "删除 " + entry.name);
  actions.append(remove);
  header.append(actions);
  const fields = document.createElement("div");
  fields.className = "command-fields";
  const input = document.createElement("input");
  input.type = "text";
  input.setAttribute("aria-label", entry.name + "的指令显示名");
  input.maxLength = Math.max(48, entry.name.length);
  input.value = displayCommand(entry);
  input.placeholder = entry.name;
  input.disabled = busy;
  input.addEventListener("input", () => {
    const value = input.value.trim().replace(/\s+/gu, " ");
    if (value && value !== entry.name) entry.settings.name = value;
    else delete entry.settings.name;
    save(false);
  });
  input.addEventListener("change", () => {
    input.value = displayCommand(entry);
    if (entry.row) return;
    for (const choice of get("help-draft-entries").querySelectorAll("option")) {
      if (choice.value === entry.name) choice.textContent = "并入 " + displayCommand(entry);
    }
  });
  fields.append(input);
  const hasChoice = targets.length > (entry.row || entry.merge ? 0 : 1);
  if ((hasChoice || entry.merge) && (entry.row || !parents.has(entry.name))) {
    const picker = document.createElement("select");
    picker.setAttribute("aria-label", entry.name + "的合并目标");
    function populate(expanded) {
      const options = [option("", "独立显示")];
      let selected = false;
      for (const target of targets) {
        if (target === entry || (!expanded && target.name !== entry.merge)) continue;
        options.push(option(target.name, "并入 " + displayCommand(target)));
        if (target.name === entry.merge) selected = true;
      }
      if (entry.merge && !selected) options.push(option(entry.merge, "跟随 " + entry.merge));
      picker.replaceChildren(...options);
      picker.value = entry.merge;
    }
    // A large dice plugin should not need one DOM option per pair of commands.
    populate(targets.length <= 60);
    if (targets.length > 60) {
      picker.addEventListener("focus", () => populate(true));
      picker.addEventListener("blur", () => populate(false));
    }
    picker.disabled = busy;
    picker.addEventListener("change", () => {
      entry.settings.merge = picker.value;
      save(true);
    });
    fields.append(picker);
  }
  card.append(header, fields);
  if (!entry.merge) card.append(noteField(entry, entry.name));
  return card;
}

function actionButton(label, callback) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.disabled = busy;
  button.addEventListener("click", callback);
  return button;
}

function toggleCommand(group, entry, remove) {
  if (remove) deleted.add(entry.id);
  else deleted.delete(entry.id);
  dirty = true;
  previewSelect.value = draftSelect.value;
  renderGroupOptions();
  renderEditor();
  renderPreview();
  message("「" + groupName(group) + "」" + (remove ? "已从帮助删除 " : "已恢复 ") + entry.name + "，保存并发布后生效。");
}

function renderUsageRows() {
  const lines = usageText.value.split("\n");
  const buttons = [];
  lines.forEach((line, index) => {
    if (!line.trim()) return;
    buttons.push(actionButton("删除 " + line.split(" — ", 1)[0], () => {
      lines.splice(index, 1);
      usageText.value = lines.join("\n");
      updateUsage();
    }));
  });
  get("help-usage-actions").replaceChildren(...buttons);
}

function updateUsage() {
  const group = data?.groups[Number(draftSelect.value)];
  if (!group?.entries.some(entry => entry.kind === "plugin")) return;
  if (usageText.value.trim()) usageDraft[group.source] = {scope: usageScope.value, text: usageText.value};
  else delete usageDraft[group.source];
  renderUsageRows();
  dirty = true;
  renderPreview();
}

function setBusy(active) {
  if (active) cancelCommandDrag();
  busy = active;
  for (const field of [...fields, draftSelect, previewSelect, usageScope, get("help-refresh"), get("help-retry")]) {
    field.disabled = active;
  }
  displayName.disabled = active || !data?.groups.length;
  for (const input of form.querySelectorAll("textarea, .help-content button, .help-content select, #help-draft-entries input")) {
    input.disabled = active || input.dataset.locked === "true";
  }
  provider.setDisabled(active);
  generate.disabled = active || !provider.available || !data?.groups.length;
  generateLocal.disabled = active || !data?.groups.length;
  generatePlugin.disabled = active || !data?.groups[Number(draftSelect.value)]?.source;
  publish.disabled = active || !data?.groups.length;
}

function refreshFields(saved, valid, edited, previous) {
  const fields = {...saved, ...edited};
  if (previous) {
    for (const key of Object.keys(previous)) {
      if (!Object.hasOwn(edited, key)) delete fields[key];
    }
  }
  return Object.fromEntries(Object.entries(fields).filter(([key]) => valid.has(key)));
}

function applySnapshot(snapshot, {keepCandidates = false, keepEdits = false} = {}) {
  const previousSource = data?.groups[Number(draftSelect.value)]?.source;
  const previewSource = data?.groups[Number(previewSelect.value)]?.source;
  const previousDraft = keepEdits ? data.draft : null;
  if (keepEdits && snapshot.draft_revision !== data.draft_revision) {
    throw new Error("已发布的帮助有变动，当前编辑仍保留。请确认后重新读取。");
  }
  data = snapshot;
  get("help-version").textContent = "编辑器 " + EDITOR_VERSION + " · 后端 " + (data.version || "未知");
  const ids = new Set(data.groups.flatMap(group => group.entries.map(entry => entry.id)));
  const sources = new Set(data.groups.map(group => group.source));
  const usageSources = new Set(data.groups.filter(group => group.entries.some(entry => entry.kind === "plugin"))
    .map(group => group.source));
  const saved = data.draft;
  groupOrder = (keepEdits ? groupOrder : saved.group_order || []).filter(source => sources.has(source));
  const previousCommands = keepEdits ? configured : saved.generated_commands || {};
  configured = Object.create(null);
  for (const [source, rows] of Object.entries(previousCommands)) {
    if (!sources.has(source)) continue;
    configured[source] = rows.filter(row => row.target ? ids.has("command:" + source + ":" + row.target) : usageSources.has(source))
      .map(row => ({...row}));
    for (const row of configured[source]) ids.add(commandId(source, row.text));
  }
  const previousLayout = keepEdits ? layout : saved.command_layout || {};
  layout = Object.create(null);
  for (const [source, rows] of Object.entries(previousLayout)) {
    if (!sources.has(source)) continue;
    layout[source] = rows.filter(item => ids.has(item.id)).map(item =>
      item.merge && !ids.has("command:" + source + ":" + item.merge) ? {...item, merge: ""} : {...item});
  }
  deleted = new Set([...(keepEdits ? deleted : saved.deleted_commands || [])].filter(id => ids.has(id)));
  notes = refreshFields(saved.descriptions, ids, keepEdits ? notes : null, previousDraft?.descriptions);
  names = refreshFields(saved.labels, sources, keepEdits ? names : null, previousDraft?.labels);
  usageDraft = Object.assign(Object.create(null),
    refreshFields(saved.usage_notes, usageSources, keepEdits ? usageDraft : null, previousDraft?.usage_notes));
  listenerCandidates = Object.assign(Object.create(null),
    refreshFields({}, usageSources, keepCandidates ? listenerCandidates : null));
  provider.setModels(data.providers, keepEdits ? provider.value : saved.provider_id);
  if (!keepEdits) {
    modelTimeout.value = String(saved.model_timeout_seconds ?? 50);
    title.value = saved.title;
    requirePrefix.checked = saved.require_wake_prefix !== false;
    imageOutput.checked = saved.image_output === true;
    listTrigger.value = saved.list_triggers.join("\n");
    pageTrigger.value = saved.help_triggers.join("\n");
    dirty = false;
  }
  renderGroupOptions();
  const previousIndex = data.groups.findIndex(group => group.source === previousSource);
  if (previousIndex >= 0) draftSelect.value = String(previousIndex);
  else draftSelect.selectedIndex = 0;
  const previewIndex = keepCandidates ? data.groups.findIndex(group => group.source === previewSource) : -1;
  previewSelect.value = previewIndex >= 0 ? String(previewIndex) : "list";
  form.hidden = false;
  get("help-retry").hidden = true;
  renderEditor();
  renderPreview();
}

async function load({keepEdits = false, keepCandidates = false} = {}) {
  if (busy) return;
  setBusy(true);
  message("正在读取已发布内容和公开目录…");
  try {
    await bridge.ready();
    applySnapshot(await bridge.apiGet("help"), {keepEdits, keepCandidates});
    if (data.version !== EDITOR_VERSION) {
      message("编辑器与插件后端版本不同，请关闭并重新打开插件页面。", "error");
    } else if (keepEdits) {
      message("已刷新公开目录，当前草稿已保留。");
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
  publicationTab.tabIndex = showHelp ? -1 : 0;
  helpTab.tabIndex = showHelp ? 0 : -1;
  get("panel-publication").hidden = showHelp;
  get("publication-actions").hidden = showHelp;
  get("panel-help").hidden = !showHelp;
  if (!showHelp) provider.close();
  if (showHelp) load({keepEdits: dirty, keepCandidates: true});
}

publicationTab.addEventListener("click", () => changeTab(false));
helpTab.addEventListener("click", () => changeTab(true));
for (const tab of [publicationTab, helpTab]) {
  tab.addEventListener("keydown", event => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const showHelp = event.key === "End" || (event.key !== "Home" && tab === publicationTab);
    const target = showHelp ? helpTab : publicationTab;
    if (target !== tab) changeTab(showHelp);
    target.focus();
  });
}
get("help-retry").addEventListener("click", () => load());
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
  setBusy(false);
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

async function generateDraft(initialStrategy, group) {
  const local = initialStrategy === "local";
  if (busy || !data?.groups.length || (!local && !provider.available)) return;
  if (!local && !modelTimeout.reportValidity()) return;
  const providerId = local ? "" : provider.value;
  const timeout = local ? {} : {model_timeout_seconds: Number(modelTimeout.value)};
  const button = group ? generatePlugin : local ? generateLocal : generate;
  const scope = group ? {source: group.source} : {};
  const target = group ? "「" + groupName(group) + "」：" : "";
  const previous = button.textContent;
  let strategy = initialStrategy;
  let offset = 0;
  let generated = 0;
  let detected = 0;
  let renamed = 0;
  let localRows = 0;
  let modelIssue = "";
  const foundCandidates = Object.create(null);
  const otherCandidates = Object.assign(Object.create(null), group ? listenerCandidates : null);
  if (group) {
    delete otherCandidates[group.source];
    previewSelect.value = draftSelect.value;
    renderPreview();
  }
  setBusy(true);
  button.textContent = "正在生成中…";
  button.setAttribute("aria-busy", "true");
  message(target + (local ? "正在整理本地资料…"
    : "正在用所选模型生成草稿，每批最长 " + timeout.model_timeout_seconds + " 秒…"));
  try {
    while (offset !== null) {
      const result = await generateBatch({
        revision: data.revision, provider_id: providerId, offset, strategy, ...timeout, ...scope,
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
      for (const [source, rows] of Object.entries(result.generated_commands || {})) {
        if (rows.length || configured[source]?.length) dirty = true;
        refreshCommands(source, rows);
        detected += rows.length;
      }
      Object.assign(foundCandidates, result.listener_candidates);
      listenerCandidates = Object.assign(Object.create(null), otherCandidates, foundCandidates);
      renamed += Object.keys(result.labels).length;
      dirty ||= generated > 0 || renamed > 0;
      offset = result.next_offset;
      strategy = result.next_strategy;
      renderGroupOptions();
      renderEditor();
      renderPreview();
      const progress = strategy === "local" ? "正在整理本地资料，"
        : result.mode === "timeout" ? "本批超时，下一批将减少条目，" : "";
      message(target + progress + "已处理 " + result.processed + "/" + result.total + " 条能力…");
    }
    const candidateGroups = Object.keys(foundCandidates).map(candidatesFor).filter(rows => rows.length);
    const candidateCount = candidateGroups.reduce((sum, rows) => sum + rows.length, 0);
    const outcome = generated || renamed ? "新增或更新 " + renamed + " 个功能名和 " + generated + " 条说明。"
      : "现有草稿已保留。";
    const fallback = modelIssue ? modelIssue + "，" + localRows + " 项改用本地资料。"
      : localRows ? "已检查 " + localRows + " 项的本地资料。" : "";
    const candidates = candidateCount
      ? " 在 " + candidateGroups.length + " 个插件中找到 " + candidateCount + " 个候选触发词，已在下拉列表中标记。"
      : "";
    const added = detected ? " 识别到 " + detected + " 条配置指令和别名，已保留删除记录。"
      : " 未识别到额外的配置指令或别名，请检查来源插件的公开范围和已加载的配置。";
    message(target + fallback + outcome + added + candidates + " 请预览后发布。", "success");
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
generatePlugin.addEventListener("click", () => {
  const group = data?.groups[Number(draftSelect.value)];
  if (group?.source) generateDraft(provider.available ? "model" : "local", group);
});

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
        generated_commands: Object.fromEntries(Object.entries(configured).filter(([, rows]) => rows.length)),
        deleted_commands: [...deleted], command_layout: layout, group_order: groupOrder,
        require_wake_prefix: requirePrefix.checked,
        list_triggers: triggerWords(listTrigger), image_output: imageOutput.checked,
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
