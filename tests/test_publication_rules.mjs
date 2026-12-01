import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";
import test from "node:test";

const source = await readFile(new URL("../views/publication/rules.js", import.meta.url), "utf8");
const {
  automaticRules, choice, isExcluded, setAutomatic, setChoices, setExcluded,
} = await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"));

const course = { name: "course", active: true };
const drawing = { name: "drawing", active: true };
const disabled = { name: "disabled", active: false };
const admin = { name: "admin", active: true, intro_restricted: true };
const own = { name: "own", active: true, intro_fixed: true };
const plugins = [course, drawing, disabled, admin, own];

test("automatic options select enabled plugins independently by category", () => {
  const rules = new Set(Object.values(automaticRules));
  for (const kind of Object.keys(automaticRules)) {
    assert.equal(choice(rules, kind, course), "all");
    assert.equal(choice(rules, kind, disabled), "none");
    assert.equal(choice(rules, kind, {name: "future", active: true}), "all");
  }
  assert.equal(choice(rules, "plugin", admin), "none");
});

test("turning off a category clears every selection in that column", () => {
  const rules = new Set([
    ...Object.values(automaticRules), "command:course:*", "command:disabled:查询",
    "command:future:查询", "tool:course:search",
  ]);
  setExcluded(rules, drawing, true);
  setAutomatic(rules, "command", false);
  for (const plugin of plugins) assert.equal(choice(rules, "command", plugin), "none");
  assert.deepEqual(rules, new Set([automaticRules.plugin, automaticRules.tool, "tool:course:search", "exclude:drawing"]));
});

test("unchecking an enabled introduction keeps other enabled selections and exact rules", () => {
  const rules = new Set([automaticRules.plugin, "plugin:disabled", "command:course:查看"]);
  setChoices(rules, "plugin", plugins, [course], false);
  assert.deepEqual(rules, new Set(["plugin:drawing", "plugin:disabled", "command:course:查看"]));
  assert.equal(choice(rules, "plugin", own), "all");
});

test("column selection applies to filtered plugins and preserves other categories", () => {
  const rules = new Set(["tool:course:lookup", "tool:drawing:lookup", "command:course:查看"]);
  assert.equal(choice(rules, "tool", course), "partial");
  setChoices(rules, "tool", plugins, [course], true);
  assert.equal(choice(rules, "tool", course), "all");
  assert.equal(choice(rules, "tool", drawing), "partial");
  setChoices(rules, "tool", plugins, [course], false);
  assert.equal(choice(rules, "tool", course), "none");
  assert.deepEqual(rules, new Set(["tool:drawing:lookup", "command:course:查看"]));
});

test("exclusions win over automatic and explicit rules and skip column selection", () => {
  const rules = new Set([automaticRules.plugin, automaticRules.command, "plugin:course", "tool:course:lookup"]);
  setExcluded(rules, course, true);
  assert.equal(isExcluded(rules, course), true);
  assert.equal(choice(rules, "plugin", course), "none");
  assert.equal(choice(rules, "command", course), "none");
  setChoices(rules, "tool", plugins, [course, drawing], true);
  assert.equal(rules.has("tool:course:*"), false);
  assert.equal(choice(rules, "tool", drawing), "all");
  setExcluded(rules, course, false);
  assert.equal(choice(rules, "plugin", course), "all");
  assert.equal(choice(rules, "tool", course), "partial");
  assert.equal(choice(rules, "command", course), "all");
});
