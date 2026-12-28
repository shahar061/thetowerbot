import { expect, test } from "vitest";
import { defaultWorkspacePath, isFleetWorkspacePath, isRerollPath } from "./workspace";

test.each([
  ["/fleet/reroll/", "/"], ["/fleet/state/", "/"],
  ["/fleet/reroll/labs/", "/labs/"], ["/fleet/reroll/history/", "/history/"],
  ["/fleet/reroll/workshop/", "/workshop/"], ["/fleet/reroll/cards/", "/cards/"],
  ["/fleet/reroll/stats/", "/stats/"], ["/fleet/reroll/runs/", "/runs/"],
  ["/fleet/reroll/ledger/", "/ledger/"], ["/fleet/reroll/strategies/", "/strategy/"],
  ["/fleet/reroll/progression/", "/milestones/"], ["/fleet/reroll/settings/", "/settings/"],
  ["/fleet/reroll/strategies/guide/", "/strategy/guide/"],
  ["/fleet/history/", "/history/"], ["/fleet/how-it-works/", "/guide/"],
  ["/fleet/reroll/unknown/", "/"], ["/fleet/reroll", "/"],
])("old workspace %s opens %s", (path, expected) => {
  expect(defaultWorkspacePath(path)).toBe(expected);
});

test.each(["/", "/labs/", "/history/", "/fleet/rerolling/", "/fleet/stateful/"])("keeps canonical or unrelated route %s", path => {
  expect(defaultWorkspacePath(path)).toBeNull();
});

test.each(["/fleet/reroll", "/fleet/reroll/", "/fleet/reroll/strategies/", "/fleet/reroll/progression/", "/fleet/reroll/history/"])("detects reroll route %s", pathname => {
  expect(isRerollPath(pathname)).toBe(true);
});
test.each(["/", "/strategy/", "/fleet/history/", "/fleet/rerolling/", "/fleet/reroll-other/"])("preserves single mode at %s", pathname => {
  expect(isRerollPath(pathname)).toBe(false);
});

test.each(["/fleet/state", "/fleet/state/", "/fleet/reroll/labs/"])("the fleet rail covers %s", pathname => {
  expect(isFleetWorkspacePath(pathname)).toBe(true);
});
test.each(["/", "/fleet/history/", "/fleet/stateful/"])("single mode keeps %s", pathname => {
  expect(isFleetWorkspacePath(pathname)).toBe(false);
});
