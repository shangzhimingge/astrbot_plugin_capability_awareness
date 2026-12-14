export const commandKinds = new Set(["command", "command_group"]);

export function commandId(source, text) {
  return "configured:" + source + ":" + text;
}

function commandRows(group, rows) {
  return rows.map(row => ({
    id: commandId(group.source, row.text), kind: "command", name: row.text,
    description: row.description, row,
  }));
}

// Keep original IDs for visibility, regeneration and undo. Names are display-only.
export function buildCommandView(group, {rows = [], saved = [], deleted = new Set(), usage}) {
  const registered = group.entries.filter(entry => commandKinds.has(entry.kind));
  const index = new Map(saved.map((item, i) => [item.id, i]));
  const all = [...registered, ...commandRows(group, rows)].map(entry => {
    const rank = index.get(entry.id) ?? saved.length;
    const settings = saved[rank] || {id: entry.id};
    return {...entry, rank, settings, merge: settings.merge ?? entry.row?.target ?? "", aliases: []};
  }).sort((a, b) => a.rank - b.rank);
  const active = all.filter(entry => !deleted.has(entry.id));
  const commands = new Map(active.filter(entry => !entry.row).map(entry => [entry.name, entry]));
  const roots = [];
  const manual = new Set((usage || "").split("\n").map(line => line.trim().split(" — ", 1)[0]));
  for (const entry of active) {
    if (entry.row) {
      if (usage !== undefined && (manual.has(entry.name) || commands.has(entry.name))) continue;
      if (entry.row.target) {
        const original = commands.get(entry.row.target);
        if (!original || (original.merge && !commands.has(original.merge))) continue;
      }
    }
    if (!entry.merge) roots.push(entry);
    else {
      const parent = commands.get(entry.merge);
      const root = parent?.merge ? commands.get(parent.merge) : parent;
      root?.aliases.push(entry);
    }
  }
  return {all, roots};
}

export function displayCommand(entry) {
  return entry.settings.name || entry.name;
}

export function previewCommand(entry) {
  const names = [entry, ...entry.aliases].map(displayCommand);
  return {...entry, name: [...new Set(names)].join(" / ")};
}

// Preserve the catalog's original indices for editing and generation.
export function orderedGroups(groups, order) {
  const ranks = new Map(order.map((source, i) => [source, i]));
  const rank = group => ranks.get(group.source) ?? ranks.size;
  return [...groups].sort((a, b) => rank(a) - rank(b));
}

// Rotate only visible sibling slots. Other groups, deleted commands and
// detached aliases retain their saved positions and all original IDs.
export function moveItem(all, siblings, from, to) {
  if (from === to || !siblings[from] || !siblings[to]) return;
  const ordered = siblings.slice();
  ordered.splice(to, 0, ...ordered.splice(from, 1));
  const members = new Set(siblings);
  let next = 0;
  for (let i = 0; i < all.length; i++) {
    if (members.has(all[i])) all[i] = ordered[next++];
  }
}
