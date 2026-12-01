export const automaticRules = {
  plugin: "plugin:*",
  tool: "tool:*:*",
  command: "command:*:*",
};

export function isExcluded(rules, plugin) {
  return rules.has("exclude:" + plugin.name);
}

export function setExcluded(rules, plugin, excluded) {
  const rule = "exclude:" + plugin.name;
  if (excluded) rules.add(rule);
  else rules.delete(rule);
}

export function canEdit(rules, kind, plugin) {
  return !isExcluded(rules, plugin) && (
    kind !== "plugin" || (!plugin.intro_fixed && !plugin.intro_restricted)
  );
}

function scope(kind, plugin) {
  return kind + ":" + plugin.name + (kind === "plugin" ? "" : ":");
}

function groupRule(kind, plugin) {
  return scope(kind, plugin) + (kind === "plugin" ? "" : "*");
}

export function choice(rules, kind, plugin) {
  if (isExcluded(rules, plugin) || (kind === "plugin" && plugin.intro_restricted)) return "none";
  if (
    (kind === "plugin" && plugin.intro_fixed) ||
    (plugin.active && rules.has(automaticRules[kind])) ||
    rules.has(groupRule(kind, plugin))
  ) return "all";

  if (kind !== "plugin") {
    const prefix = scope(kind, plugin);
    for (const rule of rules) {
      if (rule.startsWith(prefix)) return "partial";
    }
  }
  return "none";
}

export function setAutomatic(rules, kind, checked) {
  if (checked) {
    rules.add(automaticRules[kind]);
  } else {
    for (const rule of rules) {
      if (rule.startsWith(kind + ":")) rules.delete(rule);
    }
  }
}

function materializeAutomatic(rules, kind, plugins) {
  if (!rules.delete(automaticRules[kind])) return;
  for (const plugin of plugins) {
    if (plugin.active && canEdit(rules, kind, plugin)) rules.add(groupRule(kind, plugin));
  }
}

export function setChoices(rules, kind, plugins, selection, checked) {
  const editable = selection.filter(plugin => canEdit(rules, kind, plugin));
  if (!checked && editable.some(plugin => plugin.active)) materializeAutomatic(rules, kind, plugins);

  for (const plugin of editable) {
    if (checked) {
      if (!(plugin.active && rules.has(automaticRules[kind]))) rules.add(groupRule(kind, plugin));
    } else if (kind === "plugin") {
      rules.delete(groupRule(kind, plugin));
    } else {
      const prefix = scope(kind, plugin);
      for (const rule of rules) {
        if (rule.startsWith(prefix)) rules.delete(rule);
      }
    }
  }
}
