import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";
import test from "node:test";

const source = await readFile(new URL("../views/publication/command-layout.js", import.meta.url), "utf8");
const {buildCommandView, previewCommand} = await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"));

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
