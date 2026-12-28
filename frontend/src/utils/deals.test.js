import test from "node:test";
import assert from "node:assert/strict";
import { formatMoney, mergeDeals } from "./deals.js";

test("deal values stay readable in dollars and cents", () => {
  assert.equal(formatMoney(0), "$0");
  assert.equal(formatMoney(0.05), "$0.05");
  assert.equal(formatMoney(10000), "$10,000");
  assert.equal(formatMoney(1500000), "$1,500,000");
});

test("a delayed list keeps all deals created since the request began", () => {
  const existing = { id: 1 };
  const first = { id: 2 };
  const second = { id: 3 };
  const created = mergeDeals([second], mergeDeals([first], []));
  assert.deepEqual(mergeDeals(created, []), [second, first]);
  assert.deepEqual(mergeDeals(created, [first, existing]), [second, first, existing]);
});

test("overlapping list and create responses show the new deal once in either order", () => {
  const created = { id: 2, title: "Saved" };
  const listed = [{ id: 1 }, { id: 2, title: "Previous" }];
  const expected = [created, listed[0]];
  assert.deepEqual(mergeDeals(mergeDeals([created], []), listed), expected);
  assert.deepEqual(mergeDeals([created], mergeDeals([], listed)), expected);
});
