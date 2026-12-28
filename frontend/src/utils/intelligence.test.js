import test from "node:test";
import assert from "node:assert/strict";
import {
  extractRecommendations,
  matchesDealRoute,
  recommendationsForTimeline,
  resolveExternalPressureScore,
} from "./intelligence.js";

test("only accept the requested deal and its own interactions", () => {
  const first = { id: 1 }, second = { id: 2 };
  assert.equal(matchesDealRoute("2", second, []), true);
  assert.equal(matchesDealRoute("2", second, [{ deal_id: 2 }]), true);
  assert.equal(matchesDealRoute("2", first, [{ deal_id: 1 }]), false);
  assert.equal(matchesDealRoute("2", second, [{ deal_id: 2 }, { deal_id: 1 }]), false);
  assert.equal(matchesDealRoute("2", second, [null]), false);
  assert.equal(matchesDealRoute("2", null, []), false);
  assert.equal(matchesDealRoute("2", second, null), false);
  assert.equal(matchesDealRoute("2e0", second, []), false);
});

test("a new timeline hides stale recommendations even when analysis finishes late", () => {
  const oldTimeline = [{ outcome: "failed" }];
  const refreshed = [{ outcome: "worked" }, ...oldTimeline];
  const actions = [{ action: "Revisit the failed strategy" }];
  const response = { timeline: oldTimeline, result: { merged_recommendations: actions } };
  assert.deepEqual(recommendationsForTimeline(null, oldTimeline), []);
  assert.deepEqual(recommendationsForTimeline(response, oldTimeline), actions);
  assert.deepEqual(recommendationsForTimeline(response, refreshed), []);
});

test("resolveExternalPressureScore reads backend intelligence_score", () => {
  assert.equal(resolveExternalPressureScore({ intelligence_score: 98 }), 98);
});

test("resolveExternalPressureScore prefers intelligence_score over fallback keys", () => {
  assert.equal(
    resolveExternalPressureScore({
      intelligence_score: 98,
      external_pressure_score: 40,
      pressure_score: 20,
    }),
    98
  );
  assert.equal(
    resolveExternalPressureScore({
      intelligence_score: 0,
      external_pressure_score: 75,
    }),
    0
  );
});

test("resolveExternalPressureScore supports legacy fallback keys", () => {
  assert.equal(
    resolveExternalPressureScore({ external_pressure_score: 64 }),
    64
  );
  assert.equal(resolveExternalPressureScore({ pressure_score: 42 }), 42);
  assert.equal(
    resolveExternalPressureScore({
      intelligence_score: null,
      external_pressure_score: undefined,
      pressure_score: 31,
    }),
    31
  );
});

test("resolveExternalPressureScore parses numeric strings and clamps to [0, 100]", () => {
  assert.equal(resolveExternalPressureScore({ intelligence_score: "85" }), 85);
  assert.equal(resolveExternalPressureScore({ intelligence_score: 125 }), 100);
  assert.equal(resolveExternalPressureScore({ intelligence_score: -10 }), 0);
});

test("resolveExternalPressureScore handles invalid, non-finite, and missing values", () => {
  assert.equal(resolveExternalPressureScore(null), 0);
  assert.equal(resolveExternalPressureScore(undefined), 0);
  assert.equal(resolveExternalPressureScore({}), 0);
  assert.equal(
    resolveExternalPressureScore({ intelligence_score: Number.NaN }),
    0
  );
  assert.equal(
    resolveExternalPressureScore({
      intelligence_score: Number.POSITIVE_INFINITY,
    }),
    0
  );
  assert.equal(
    resolveExternalPressureScore({ intelligence_score: "not-a-number" }),
    0
  );
  assert.equal(resolveExternalPressureScore({ intelligence_score: "   " }), 0);
  assert.equal(resolveExternalPressureScore({ intelligence_score: true }), 0);
  assert.equal(
    resolveExternalPressureScore({
      intelligence_score: Number.NaN,
      external_pressure_score: 55,
    }),
    55
  );
  assert.equal(
    resolveExternalPressureScore({
      intelligence_score: [],
      external_pressure_score: 45,
    }),
    45
  );
});

test("extractRecommendations prefers merged_recommendations from orchestrator", () => {
  const highRec = { action: "Lead with SOC2", priority: "HIGH" };
  const mediumRec = { action: "Send battlecard", priority: "MEDIUM" };

  const result = extractRecommendations({
    merged_recommendations: [highRec, mediumRec],
    agent_results: [
      { recommendations: [mediumRec] },
      { recommendations: [highRec] },
    ],
  });

  assert.deepEqual(result, [highRec, mediumRec]);
});

test("extractRecommendations falls back when merged_recommendations is absent", () => {
  const rec1 = { action: "Action 1", priority: "HIGH" };
  const rec2 = { action: "Action 2", priority: "MEDIUM" };

  assert.deepEqual(
    extractRecommendations({
      agent_results: [{ recommendations: [rec1] }, { recommendations: [rec2] }],
    }),
    [rec1, rec2]
  );
  assert.deepEqual(extractRecommendations({ recommendations: [rec1] }), [rec1]);
  assert.deepEqual(extractRecommendations({ actions: [rec2] }), [rec2]);
  assert.deepEqual(extractRecommendations(null), []);
});
