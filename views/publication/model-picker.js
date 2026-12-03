export function createModelPicker(onChange) {
  const get = id => document.getElementById(id);
  const trigger = get("help-provider");
  const valueLabel = get("help-provider-value");
  const panel = get("help-provider-panel");
  const sourceFilter = get("help-provider-source");
  const search = get("help-provider-search");
  const results = get("help-provider-results");
  const empty = get("help-provider-empty");
  const clear = get("help-provider-clear");
  const collator = new Intl.Collator("zh-CN", {numeric: true, sensitivity: "base"});
  let models = new Map();
  let groups = [];
  let selected = "";

  function updateLabel() {
    const label = selected ? selected + (models.has(selected) ? "" : "（当前不可用）") : "请选择模型";
    valueLabel.textContent = label;
    trigger.title = label;
    clear.hidden = !selected;
  }

  function close(restoreFocus = false) {
    if (panel.hidden) return;
    panel.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    if (restoreFocus) trigger.focus();
  }

  function choose(id) {
    const changed = id !== selected;
    selected = id;
    updateLabel();
    close(true);
    if (changed) onChange();
  }

  function renderResults() {
    const fragment = document.createDocumentFragment();
    const query = search.value.normalize("NFKC").trim().toLowerCase();
    let count = 0;
    for (const [index, group] of groups.entries()) {
      if (sourceFilter.value && sourceFilter.value !== String(index)) continue;
      const matching = group.models.filter(model =>
        [model.id, model.model, group.label].some(value => value.normalize("NFKC").toLowerCase().includes(query))
      );
      if (!matching.length) continue;

      const section = document.createElement("section");
      section.className = "model-source";
      const heading = document.createElement("h3");
      heading.textContent = group.label;
      section.append(heading);
      for (const model of matching) {
        const row = document.createElement("button");
        row.type = "button";
        row.className = "model-entry";
        row.title = model.id;
        row.setAttribute("aria-pressed", String(model.id === selected));
        const name = document.createElement("span");
        name.className = "model-entry-name";
        name.textContent = model.id;
        row.append(name);
        if (model.model && model.model !== model.id) {
          const detail = document.createElement("span");
          detail.className = "model-entry-detail";
          detail.textContent = model.model;
          row.append(detail);
        }
        row.addEventListener("click", () => choose(model.id));
        section.append(row);
      }
      count += matching.length;
      fragment.append(section);
    }
    results.replaceChildren(fragment);
    results.scrollTop = 0;
    empty.hidden = count > 0;
    empty.textContent = models.size ? "没有符合条件的模型。" : "当前没有可用的聊天模型。";
  }

  function position() {
    if (panel.hidden) return;
    const rect = trigger.getBoundingClientRect();
    const edge = 8;
    const gap = 6;
    if (rect.bottom < edge || rect.top > window.innerHeight - edge) {
      close();
      return;
    }
    const width = Math.min(Math.max(436, rect.width), window.innerWidth - edge * 2);
    const below = window.innerHeight - rect.bottom - gap;
    const above = rect.top - gap;
    const opensUp = below < 340 && above > below;
    panel.style.width = width + "px";
    panel.style.left = Math.max(edge, Math.min(rect.left, window.innerWidth - width - edge)) + "px";
    panel.style.maxHeight = Math.min(428, (opensUp ? above : below) - edge) + "px";
    panel.style.top = opensUp ? "auto" : rect.bottom + gap + "px";
    panel.style.bottom = opensUp ? window.innerHeight - rect.top + gap + "px" : "auto";
  }

  function open() {
    if (trigger.disabled) return;
    sourceFilter.value = "";
    search.value = "";
    panel.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
    renderResults();
    position();
    if (!panel.hidden) search.focus();
  }

  trigger.addEventListener("click", () => panel.hidden ? open() : close());
  sourceFilter.addEventListener("change", renderResults);
  search.addEventListener("input", renderResults);
  clear.addEventListener("click", () => choose(""));
  document.addEventListener("pointerdown", event => {
    if (!panel.contains(event.target) && !trigger.contains(event.target)) close();
  });
  document.addEventListener("focusin", event => {
    if (!panel.contains(event.target) && !trigger.contains(event.target)) close();
  });
  document.addEventListener("keydown", event => {
    if (!panel.hidden && event.key === "Escape") {
      event.preventDefault();
      close(true);
    }
  });
  panel.addEventListener("keydown", event => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const rows = Array.from(results.querySelectorAll("button"));
    const current = rows.indexOf(document.activeElement);
    if (current < 0 && event.target !== search) return;
    event.preventDefault();
    const next = event.key === "ArrowDown" ? rows[current + 1] : rows[current - 1];
    (next || (event.key === "ArrowUp" ? search : null))?.focus();
  });
  window.addEventListener("resize", position);
  window.addEventListener("scroll", position, true);

  return {
    get value() { return selected; },
    get available() { return models.has(selected); },
    setModels(available, selection) {
      close();
      const bySource = new Map();
      models = new Map(available.map(model => [model.id, model]));
      for (const model of models.values()) {
        const source = model.source || "";
        if (!bySource.has(source)) bySource.set(source, []);
        bySource.get(source).push(model);
      }
      groups = Array.from(bySource, ([source, rows]) => ({
        source, label: source || "未分组", models: rows.sort((a, b) => collator.compare(a.id, b.id)),
      })).sort((a, b) => Number(!a.source) - Number(!b.source) || collator.compare(a.label, b.label));
      sourceFilter.replaceChildren(new Option("全部来源", ""), ...groups.map((group, index) =>
        new Option(group.label, String(index))
      ));
      sourceFilter.disabled = groups.length < 2;
      selected = selection;
      updateLabel();
    },
    setDisabled(disabled) {
      trigger.disabled = disabled;
      if (disabled) close();
    },
    close,
  };
}
