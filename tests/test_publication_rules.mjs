import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";
import test from "node:test";

const source = await readFile(new URL("../views/publication/rules.js", import.meta.url), "utf8");
const {
  automaticRule, groupSelection, introSelected, materializePluginRules, setGroup, setIntroductions,
} = await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"));

const course = { name: "course", active: true };
const disabled = { name: "disabled", active: false };
const admin = { name: "admin", intro_restricted: true };
const own = { name: "own", intro_fixed: true };
const plugins = [course, disabled, admin, own];

test("unchecking one plugin replaces the wildcard with the other checked introductions", () => {
  const rules = new Set([automaticRule, "command:course:查看"]);
  assert.equal(introSelected(rules, course), true);
  assert.equal(introSelected(rules, admin), false);
  setIntroductions(rules, plugins, [course], false);
  assert.deepEqual(rules, new Set(["plugin:disabled", "command:course:查看"]));
  assert.equal(introSelected(rules, own), true);
});

test("turning off future publication keeps the current selection and existing rules", () => {
  const rules = new Set([automaticRule, "tool:other:search", "plugin:missing"]);
  materializePluginRules(rules, plugins);
  assert.deepEqual(rules, new Set(["plugin:course", "plugin:disabled", "plugin:missing", "tool:other:search"]));
});

test("individual legacy selections remain partial until the owner changes that group", () => {
  const rules = new Set(["tool:course:lookup", "tool:another:lookup", "command:course:查看"]);
  assert.equal(groupSelection(rules, "tool", "course"), "partial");
  setGroup(rules, "tool", "course", true);
  assert.equal(groupSelection(rules, "tool", "course"), "all");
  setGroup(rules, "tool", "course", false);
  assert.equal(groupSelection(rules, "tool", "course"), "none");
  assert.deepEqual(rules, new Set(["tool:another:lookup", "command:course:查看"]));
});
