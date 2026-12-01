export const automaticRules = {
  plugin: "plugin:*",
  tool: "tool:*:*",
  command: "command:*:*",
};

export function canEdit(kind, plugin) {
  return kind !== "plugin" || (!plugin.intro_fixed && !plugin.intro_restricted);
}

function scope(kind, plugin) {
  return kind + ":" + plugin.name + (kind === "plugin" ? "" : ":");
}

function groupRule(kind, plugin) {
  return scope(kind, plugin) + (kind === "plugin" ? "" : "*");
}

export function choice(rules, kind, plugin) {
  if (kind === "plugin" && plugin.intro_restricted) return "none";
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

export function setAutomatic(rules, kind, plugins, checked) {
  const rule = automaticRules[kind];
  if (checked) {
    rules.add(rule);
  } else if (rules.delete(rule)) {
    for (const plugin of plugins) {
      if (plugin.active && canEdit(kind, plugin)) rules.add(groupRule(kind, plugin));
    }
  }
}

export function setChoices(rules, kind, plugins, selection, checked) {
  const editable = selection.filter(plugin => canEdit(kind, plugin));
  if (!checked && editable.some(plugin => plugin.active)) setAutomatic(rules, kind, plugins, false);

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
