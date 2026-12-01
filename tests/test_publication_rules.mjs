import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";
import test from "node:test";

const source = await readFile(new URL("../views/publication/rules.js", import.meta.url), "utf8");
const {
  automaticRules, choice, setAutomatic, setChoices,
} = await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"));

const course = { name: "course", active: true };
const drawing = { name: "drawing", active: true };
const disabled = { name: "disabled", active: false };
const admin = { name: "admin", active: true, intro_restricted: true };
const own = { name: "own", active: true, intro_fixed: true };
const plugins = [course, drawing, disabled, admin, own];

test("automatic rules select enabled plugins independently by category", () => {
  const rules = new Set(Object.values(automaticRules));
  for (const kind of Object.keys(automaticRules)) {
    assert.equal(choice(rules, kind, course), "all");
    assert.equal(choice(rules, kind, disabled), "none");
    assert.equal(choice(rules, kind, {name: "future", active: true}), "all");
  }
  assert.equal(choice(rules, "plugin", admin), "none");
  setAutomatic(rules, "command", plugins, false);
  assert.equal(choice(rules, "command", course), "all");
  assert.equal(choice(rules, "command", {name: "future", active: true}), "none");
  assert.equal(choice(rules, "tool", {name: "future", active: true}), "all");
});

test("unchecking an enabled introduction keeps other enabled selections and exact rules", () => {
  const rules = new Set([automaticRules.plugin, "plugin:disabled", "command:course:查看"]);
  setChoices(rules, "plugin", plugins, [course], false);
  assert.deepEqual(rules, new Set(["plugin:drawing", "plugin:disabled", "command:course:查看"]));
  assert.equal(choice(rules, "plugin", own), "all");
});

test("turning off automatic introductions does not preselect disabled or future plugins", () => {
  const rules = new Set([automaticRules.plugin, "tool:other:search", "plugin:missing"]);
  setAutomatic(rules, "plugin", plugins, false);
  assert.deepEqual(rules, new Set(["plugin:course", "plugin:drawing", "plugin:missing", "tool:other:search"]));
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
