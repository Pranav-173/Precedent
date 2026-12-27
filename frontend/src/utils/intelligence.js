// Route parameters are strings. The API returns numeric IDs on both the
// deal and every timeline entry, including freshly saved interactions.
export function matchesDealRoute(routeId, deal, timeline) {
  return Number.isSafeInteger(deal?.id) && deal.id > 0 &&
    /^\d+$/.test(routeId) && Number(routeId) === deal.id &&
    Array.isArray(timeline) && timeline.every(row => row?.deal_id === deal.id);
}

/**
 * Resolve the 0-100 external pressure score from a deal intelligence brief.
 *
 * The backend (`GET /intelligence/brief/{deal_id}`) returns `intelligence_score`.
 * Legacy/fallback keys (`external_pressure_score`, `pressure_score`) are also
 * supported. Non-finite or non-numeric values are skipped, and valid scores are
 * clamped to the [0, 100] range.
 */
export function resolveExternalPressureScore(intelligence) {
  const candidates = [
    intelligence?.intelligence_score,
    intelligence?.external_pressure_score,
    intelligence?.pressure_score,
  ];

  for (const candidate of candidates) {
    if (typeof candidate === "number") {
      if (Number.isFinite(candidate)) {
        return Math.min(100, Math.max(0, candidate));
      }
      continue;
    }

    if (typeof candidate === "string" && candidate.trim() !== "") {
      const parsed = Number(candidate);
      if (Number.isFinite(parsed)) {
        return Math.min(100, Math.max(0, parsed));
      }
    }
  }

  return 0;
}

// Each timeline refresh replaces the array. A slow analysis response still
// belongs to the snapshot sent with its request, even after a new entry.
export function recommendationsForTimeline(analysis, timeline) {
  if (!analysis || analysis.timeline !== timeline) return [];
  return extractRecommendations(analysis.result);
}

/**
 * Extract prioritized recommendations from an agent analysis response.
 *
 * Prefers the orchestrator's deduplicated, priority-sorted
 * `merged_recommendations` array when present, and falls back to
 * `recommendations`, per-agent `agent_results[*].recommendations`, or `actions`.
 */
export function extractRecommendations(analysis) {
  if (
    Array.isArray(analysis?.merged_recommendations) &&
    analysis.merged_recommendations.length > 0
  ) {
    return [...analysis.merged_recommendations];
  }

  const recommendations = [];

  if (Array.isArray(analysis?.recommendations)) {
    recommendations.push(...analysis.recommendations);
  }

  if (Array.isArray(analysis?.agent_results)) {
    analysis.agent_results.forEach((agent) => {
      if (Array.isArray(agent?.recommendations)) {
        recommendations.push(...agent.recommendations);
      }
    });
  }

  if (Array.isArray(analysis?.actions)) {
    recommendations.push(...analysis.actions);
  }

  return recommendations;
}
