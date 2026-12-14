import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";
import test from "node:test";

const source = await readFile(new URL("../views/publication/command-layout.js", import.meta.url), "utf8");
const {buildCommandView, moveItem, orderedGroups, previewCommand} = await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"));

const group = {
  source: "server",
  entries: ["motd", "motdb"].map(name => ({id: "command:server:" + name, kind: "command", name})),
};
const rows = [{text: "mc", target: ""}, {text: "java", target: "motd"}];
const preview = options => buildCommandView(group, {rows, usage: "", ...options})
  .roots.map(entry => previewCommand(entry).name);

test("known aliases join the original command; custom triggers remain editable", () => {
  assert.deepEqual(preview(), ["motd / java", "motdb", "mc"]);
  const {all} = buildCommandView(group, {rows});
  all[2].settings.name = "查服";
  all[2].settings.merge = "motd";
  const saved = [all[1], all[0], all[3], all[2]].map(entry => entry.settings);
  assert.deepEqual(preview({saved}), ["motdb", "motd / java / 查服"]);
  assert.deepEqual(preview({saved, rows: [...rows].reverse()}), ["motdb", "motd / java / 查服"]);
  assert.equal(rows[0].text, "mc");
  assert.equal(saved[3].id, "configured:server:mc");
});

test("manual split does not detach alias visibility from the original command", () => {
  const saved = [{id: "configured:server:java", merge: "", name: "查状态"}];
  assert.deepEqual(preview({saved}), ["查状态", "motd", "motdb", "mc"]);
  const deleted = new Set(["command:server:motd"]);
  assert.deepEqual(preview({saved, deleted}), ["motdb", "mc"]);
  deleted.clear();
  assert.equal(preview({saved, deleted})[0], "查状态");
});

test("registered merges carry their aliases and respect deleted parents and duplicate usage", () => {
  const saved = [{id: "command:server:motd", merge: "motdb"}];
  assert.deepEqual(preview({saved, usage: "mc — 示例"}), ["motdb / motd / java"]);
  assert.deepEqual(preview({saved, deleted: new Set(["command:server:motdb"])}), ["mc"]);
});

test("top, bottom and intermediate drops rotate siblings instead of swapping endpoints", () => {
  const all = Array.from({length: 123}, (_, i) => ({id: i}));
  const siblings = all.slice();
  moveItem(all, siblings, 122, 0);
  assert.deepEqual(all, [siblings[122], ...siblings.slice(0, 122)]);
  moveItem(all, all.slice(), 0, 122);
  assert.deepEqual(all, siblings);
  moveItem(all, siblings, 1, 4);
  assert.deepEqual(all.slice(0, 6).map(item => item.id), [0, 2, 3, 4, 1, 5]);
  moveItem(all, all.slice(), 4, 1);
  assert.deepEqual(all, siblings);
});

test("moving commands carries aliases, preserving hidden slots, edits and merge targets", () => {
  const options = {
    rows: [...rows, {text: "hidden"}, {text: "be", target: "motdb"}],
    saved: [{id: "command:server:motd", name: "查询"}, {id: "configured:server:mc", merge: "motd"}],
    deleted: new Set(["configured:server:hidden"]),
  };
  let view = buildCommandView(group, options);
  const hidden = view.all.findIndex(entry => entry.name === "hidden");
  moveItem(view.all, view.roots, 0, 1);
  options.saved = view.all.map(entry => entry.settings);
  assert.deepEqual(preview(options), ["motdb / be", "查询 / mc / java"]);
  view = buildCommandView(group, options);
  moveItem(view.all, view.roots[1].aliases, 1, 0);
  options.saved = view.all.map(entry => entry.settings);
  assert.deepEqual(preview(options), ["motdb / be", "查询 / java / mc"]);
  assert.equal(options.saved[hidden].id, "configured:server:hidden");
  assert.equal(options.saved.find(item => item.id === "configured:server:mc").merge, "motd");
});

test("feature order keeps source identities, hidden slots and stable defaults for new groups", () => {
  const catalog = ["a", "", "hidden", "b", "c"].map(source => ({source}));
  const all = orderedGroups(catalog, []);
  const visible = all.filter(group => group.source !== "hidden");
  moveItem(all, visible, 3, 0);
  const order = all.map(group => group.source);
  assert.deepEqual(order, ["c", "a", "hidden", "", "b"]);
  const current = [...catalog.slice(0, 3), catalog[4], {source: "d"}, {source: "e"}];
  assert.deepEqual(orderedGroups(current, order).map(g => g.source), ["c", "a", "hidden", "", "d", "e"]);
  assert.equal(orderedGroups(current, order)[0], catalog[4]);
  assert.deepEqual(catalog.map(g => g.source), ["a", "", "hidden", "b", "c"]);
});
