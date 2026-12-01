export const automaticRule = "plugin:*";

export function canEditIntro(plugin) {
  return !plugin.intro_fixed && !plugin.intro_restricted;
}

export function introSelected(rules, plugin) {
  return !plugin.intro_restricted && (
    plugin.intro_fixed || rules.has(automaticRule) || rules.has("plugin:" + plugin.name)
  );
}

export function materializePluginRules(rules, plugins) {
  if (!rules.delete(automaticRule)) return;
  for (const plugin of plugins.filter(canEditIntro)) {
    rules.add("plugin:" + plugin.name);
  }
}

export function setIntroductions(rules, plugins, selectedPlugins, checked) {
  const editable = selectedPlugins.filter(canEditIntro);
  if (!editable.length || (checked && rules.has(automaticRule))) return;
  if (!checked) materializePluginRules(rules, plugins);
  for (const plugin of editable) {
    const key = "plugin:" + plugin.name;
    if (checked) rules.add(key);
    else rules.delete(key);
  }
}

export function groupSelection(rules, kind, name) {
  const prefix = kind + ":" + name + ":";
  if (rules.has(prefix + "*")) return "all";
  return [...rules].some(rule => rule.startsWith(prefix)) ? "partial" : "none";
}

export function setGroup(rules, kind, name, checked) {
  const prefix = kind + ":" + name + ":";
  if (checked) {
    rules.add(prefix + "*");
  } else {
    for (const rule of rules) {
      if (rule.startsWith(prefix)) rules.delete(rule);
    }
  }
}
