"""
Phase 3 & 4 Tests — Intelligence Engine and AI Agents

Tests are self-contained and do not require a running DB or external APIs.
"""

import sys
import os
from dataclasses import replace

# Ensure backend is on path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from backend.app.models.schemas import DealCreate

from backend.app.intelligence.competitor_service import competitor_service
from backend.app.intelligence.market_events_service import market_events_service
from backend.app.intelligence.deal_intelligence import deal_intelligence_aggregator
from backend.app.agents.risk_analyst import RiskAnalystAgent
from backend.app.agents.next_best_action import NextBestActionAgent
from backend.app.agents.orchestrator import orchestrator
from backend.app.routes.phase34_router import register_phase34_routes


# ── Phase 3: Intelligence Engine ──────────────────────────────────────────

class TestCompetitorService:
    def test_all_competitors_returns_list(self):
        names = competitor_service.all_competitors()
        assert isinstance(names, list)
        assert len(names) >= 1

    def test_known_competitor_profile(self):
        profile = competitor_service.get_profile("SalesForce")
        assert profile is not None
        assert profile.name == "SalesForce"
        assert len(profile.known_strengths) > 0
        assert len(profile.known_weaknesses) > 0

    def test_unknown_competitor_returns_none(self):
        profile = competitor_service.get_profile("NonExistentCRM")
        assert profile is None

    def test_signals_for_deal_returns_sorted(self):
        signals = competitor_service.signals_for_deal(customer_industry="SaaS")
        impacts = [s.impact for s in signals]
        # HIGH should come before MEDIUM which comes before LOW
        impact_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        orders = [impact_order[i] for i in impacts]
        assert orders == sorted(orders)

    def test_industry_filter_intersects_the_requested_competitors(self):
        signals = competitor_service.signals_for_deal
        assert [s.name for s in signals("  mArKeTinG  ")] == ["HubSpot"]
        assert [s.name for s in signals("CRM/SMB")] == ["Pipedrive"]
        assert signals("SaaS", ["HubSpot"]) == []
        assert signals(None, []) == []
        assert signals("CRM") == signals(None)
        assert signals("Unknown sector") == signals(None)
        assert signals("   ") == signals(None)

    def test_threats_summary_structure(self):
        summary = competitor_service.threats_summary("enterprise")
        assert "high_impact" in summary
        assert "medium_impact" in summary
        assert "total" in summary


class TestMarketEventsService:
    def test_all_events_not_empty(self):
        events = market_events_service.all_events()
        assert len(events) >= 1

    def test_all_events_sorted_by_impact(self):
        events = market_events_service.all_events()
        scores = [e.impact_score for e in events]
        assert scores == sorted(scores, reverse=True)

    def test_filter_by_min_impact(self):
        events = market_events_service.events_for_deal(min_impact=8)
        assert all(e.impact_score >= 8 for e in events)

    def test_high_impact_summary_structure(self):
        summary = market_events_service.high_impact_summary("SaaS")
        assert "count" in summary
        assert "events" in summary
        assert isinstance(summary["events"], list)


class TestDealIntelligenceAggregator:
    def _sample_brief(self):
        return deal_intelligence_aggregator.build_brief(
            deal_id=1,
            deal_title="Enterprise CRM Rollout",
            customer_name="Acme Corp",
            customer_industry="SaaS",
            deal_stage="Discovery",
            deal_value=150_000.0,
            risk_level="MEDIUM",
        )

    def test_brief_has_required_fields(self):
        brief = self._sample_brief()
        assert brief.deal_id == 1
        assert brief.deal_title == "Enterprise CRM Rollout"
        assert isinstance(brief.competitor_signals, list)
        assert isinstance(brief.market_events, list)
        assert isinstance(brief.key_risks, list)
        assert isinstance(brief.key_opportunities, list)
        assert 0 <= brief.intelligence_score <= 100

    def test_brief_to_dict(self):
        brief = self._sample_brief()
        d = brief.to_dict()
        assert isinstance(d, dict)
        assert "intelligence_score" in d

    def test_high_risk_increases_score(self):
        low = deal_intelligence_aggregator.build_brief(
            deal_id=2, deal_title="T", customer_name="C",
            customer_industry=None, deal_stage="Discovery",
            deal_value=10_000, risk_level="LOW"
        )
        high = deal_intelligence_aggregator.build_brief(
            deal_id=3, deal_title="T", customer_name="C",
            customer_industry=None, deal_stage="Discovery",
            deal_value=10_000, risk_level="HIGH"
        )
        assert high.intelligence_score > low.intelligence_score

    def test_sample_nexora_brief_score(self):
        brief = deal_intelligence_aggregator.build_brief(
            deal_id=1,
            deal_title="Nexora Enterprise Platform Deal",
            customer_name="Nexora Technologies",
            customer_industry="Enterprise Software",
            deal_stage="Negotiation",
            deal_value=2_400_000.0,
            risk_level="MEDIUM",
        )
        assert [e["event_id"] for e in brief.market_events] == [
            "EVT-002", "EVT-004", "EVT-005", "EVT-006"
        ]
        # Negotiation excludes early funding and adoption signals (4 + 3 points).
        assert brief.intelligence_score == 91
        assert brief.to_dict()["intelligence_score"] == 91

    def test_score_clamped_to_100(self):
        brief = deal_intelligence_aggregator.build_brief(
            deal_id=4,
            deal_title="Max Pressure Deal",
            customer_name="Nexora Technologies",
            customer_industry="Enterprise Software",
            deal_stage="Negotiation",
            deal_value=2_400_000.0,
            risk_level="HIGH",
        )
        assert brief.intelligence_score == 100


# ── Phase 4: AI Agents ────────────────────────────────────────────────────

def _make_context(
    deal_id=10,
    stage="Discovery",
    risk_level="MEDIUM",
    deal_value=80_000.0,
    interactions=None,
    stakeholders=None,
):
    brief = deal_intelligence_aggregator.build_brief(
        deal_id=deal_id,
        deal_title="Test Deal",
        customer_name="Beta Corp",
        customer_industry="SaaS",
        deal_stage=stage,
        deal_value=deal_value,
        risk_level=risk_level,
    )
    return {
        "brief": brief.to_dict(),
        "interactions": interactions or [],
        "stakeholders": stakeholders or [],
    }


class TestRiskAnalystAgent:
    def test_returns_agent_result(self):
        agent = RiskAnalystAgent()
        result = agent.analyze(_make_context())
        assert result.agent_name == "RiskAnalyst"
        assert isinstance(result.recommendations, list)
        assert isinstance(result.risks_identified, list)
        assert result.confidence in ("HIGH", "MEDIUM", "LOW")

    def test_no_stakeholders_generates_risk(self):
        agent = RiskAnalystAgent()
        result = agent.analyze(_make_context(stakeholders=[]))
        risk_texts = " ".join(result.risks_identified).lower()
        # Should flag missing stakeholder mapping
        assert any("stakeholder" in r.action.lower() for r in result.recommendations)

    def test_negative_sentiment_generates_recommendation(self):
        agent = RiskAnalystAgent()
        interactions = [{"id": 1, "type": "call", "summary": "bad call", "sentiment": "negative", "outcome": "failed"}]
        result = agent.analyze(_make_context(interactions=interactions))
        rec_actions = [r.action.lower() for r in result.recommendations]
        assert any("reset" in a or "follow" in a or "call" in a for a in rec_actions)

    def test_high_risk_deal_value_generates_exec_rec(self):
        agent = RiskAnalystAgent()
        result = agent.analyze(_make_context(stage="Prospecting", deal_value=250_000))
        rec_actions = [r.action.lower() for r in result.recommendations]
        assert any("exec" in a or "sponsor" in a for a in rec_actions)


class TestNextBestActionAgent:
    def test_uses_only_the_latest_outcome_in_a_newest_first_timeline(self):
        agent = NextBestActionAgent()
        older = {"id": 2, "outcome": "failed", "strategy": "Old strategy"}
        for outcome in ("worked", "neutral", None):
            latest = {"id": 3, "outcome": outcome}
            result = agent.analyze(_make_context(interactions=[latest, older]))
            assert not any("failed strategy" in r.action for r in result.recommendations)

        for strategy in ("Current strategy", None, "  "):
            latest = {"id": 3, "outcome": "failed", "strategy": strategy}
            result = agent.analyze(_make_context(interactions=[latest, older]))
            actions = [r.action for r in result.recommendations if "failed strategy" in r.action]
            assert len(actions) == 1
            assert ("Current strategy" if strategy == "Current strategy" else "previous approach") in actions[0]

    def test_open_stages_still_advance(self):
        agent = NextBestActionAgent()
        for stage, target in [("Prospecting", "Discovery"), ("Discovery", "Proposal"),
                              ("Proposal", "Negotiation"), ("Negotiation", "Closed Won")]:
            result = agent.analyze(_make_context(stage=stage))
            assert target in result.recommendations[0].expected_impact

    def test_returns_agent_result(self):
        agent = NextBestActionAgent()
        result = agent.analyze(_make_context())
        assert result.agent_name == "NextBestAction"
        assert len(result.recommendations) >= 1

    def test_no_interactions_warns_and_recommends_log(self):
        agent = NextBestActionAgent()
        result = agent.analyze(_make_context(interactions=[]))
        assert any("log" in r.action.lower() or "interaction" in r.action.lower()
                   for r in result.recommendations)

    def test_stage_playbook_recommendation_present(self):
        agent = NextBestActionAgent()
        result = agent.analyze(_make_context(stage="Proposal"))
        # Primary recommendation should reference proposal stage
        assert len(result.recommendations) >= 1

    def test_stakeholder_concern_generates_recommendation(self):
        agent = NextBestActionAgent()
        stakeholders = [{"id": 1, "name": "Alice", "role": "CTO", "concern": "Security compliance"}]
        result = agent.analyze(_make_context(stakeholders=stakeholders))
        rec_actions = " ".join(r.action for r in result.recommendations).lower()
        assert "alice" in rec_actions or "concern" in rec_actions or "security" in rec_actions


class TestOrchestrator:
    def test_merge_uses_full_action_and_preserves_the_highest_priority(self):
        result = NextBestActionAgent().analyze(_make_context())
        prefix = "Schedule a review with the customer's procurement team to discuss "
        first = replace(result.recommendations[0], action=prefix + "the invoice", priority="LOW")
        second = replace(first, action=prefix + "the deadline", priority="MEDIUM")
        duplicate = replace(first, action=" " + first.action.upper() + " ", priority="HIGH")
        merged = orchestrator._merge_recommendations([
            replace(result, recommendations=[first, second]),
            replace(result, recommendations=[duplicate]),
        ])
        assert merged == [duplicate, second]

    def test_orchestrator_runs_all_agents(self):
        result = orchestrator.run(
            deal_id=99,
            deal_title="Orch Test Deal",
            customer_name="Gamma Ltd",
            customer_industry="SaaS",
            deal_stage="Negotiation",
            deal_value=200_000.0,
            risk_level="HIGH",
            interactions=[
                {"id": 1, "type": "meeting", "summary": "tough negotiation", "sentiment": "negative", "outcome": "neutral"}
            ],
            stakeholders=[
                {"id": 1, "name": "Bob", "role": "CFO", "concern": "ROI proof"},
            ],
        )
        assert "agent_results" in result
        assert len(result["agent_results"]) == 2  # RiskAnalyst + NextBestAction
        assert "merged_recommendations" in result
        assert "all_risks" in result
        assert "intelligence_score" in result
        assert len(result["merged_recommendations"]) >= 1

    def test_merged_recs_sorted_by_priority(self):
        result = orchestrator.run(
            deal_id=100,
            deal_title="Sort Test",
            customer_name="Delta Inc",
            customer_industry=None,
            deal_stage="Discovery",
            deal_value=50_000.0,
            risk_level="MEDIUM",
            interactions=[],
            stakeholders=[],
        )
        priorities = [r["priority"] for r in result["merged_recommendations"]]
        order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        assert [order[p] for p in priorities] == sorted([order[p] for p in priorities])


class TestPhase34Routes:
    @staticmethod
    def _client():
        app = FastAPI()
        register_phase34_routes(app)
        return TestClient(app)

    def test_deal_creation_accepts_only_finite_nonnegative_values(self):
        fields = {"title": "Example", "customer_name": "Example"}
        assert DealCreate(**fields).value == 0
        for value in (0, 0.25, 1_000_000):
            assert DealCreate(**fields, value=value).value == value
        for value in (-0.01, "-1", "NaN", "Infinity"):
            try:
                DealCreate(**fields, value=value)
            except ValidationError as exc:
                assert exc.errors()[0]["loc"] == ("value",)
            else:
                raise AssertionError(f"Accepted invalid deal value {value}")

    def test_analysis_and_briefs_reject_invalid_values(self):
        fields = {"deal_title": "Sample", "customer_name": "Example",
                  "deal_stage": "Proposal", "risk_level": "MEDIUM"}
        with self._client() as client:
            for value, status in [(-1, 422), ("Infinity", 422), (0, 200), (0.25, 200)]:
                deal = dict(fields, deal_value=value)
                brief = client.get("/intelligence/brief/1", params=deal)
                analysis = client.post("/agents/analyze", json=dict(deal, deal_id=1))
                assert brief.status_code == analysis.status_code == status

    def test_analysis_and_briefs_validate_stage_and_risk(self):
        fields = {"deal_title": "Sample", "customer_name": "Example",
                  "deal_stage": "Closed Won", "risk_level": "LOW", "deal_value": 1000}
        with self._client() as client:
            for field, value in [
                ("deal_stage", "Closed Won "), ("deal_stage", "closed lost"),
                ("deal_stage", "Unknown"), ("risk_level", "INVALID"), ("risk_level", ""),
            ]:
                deal = {**fields, field: value}
                brief = client.get("/intelligence/brief/1", params=deal)
                analysis = client.post("/agents/analyze", json=dict(deal, deal_id=1))
                for response in (brief, analysis):
                    assert response.status_code == 422
                    assert response.json()["detail"][0]["loc"][-1] == field
            for stage, risk in [("Closed Won", "LOW"), ("Closed Lost", "HIGH")]:
                deal = dict(fields, deal_stage=stage, risk_level=risk)
                brief = client.get("/intelligence/brief/1", params=deal).json()
                assert brief["deal_stage"] == stage
                assert brief["risk_level"] == risk

    def test_analysis_and_briefs_validate_required_text(self):
        fields = {"deal_title": " Renewal ", "customer_name": " Acme ",
                  "deal_value": 1000, "deal_stage": "Proposal", "risk_level": "MEDIUM"}
        with self._client() as client:
            for field in ("deal_title", "customer_name"):
                invalid = {**fields, field: " \t  "}
                assert client.get("/intelligence/brief/1", params=invalid).status_code == 422
                assert client.post("/agents/analyze", json=dict(invalid, deal_id=1)).status_code == 422
            interaction = {"id": 1, "type": "note", "summary": "  \n"}
            response = client.post("/agents/analyze", json=dict(
                fields, deal_id=1, interactions=[interaction],
            ))
            assert response.status_code == 422
            brief = client.get("/intelligence/brief/1", params=fields).json()
            assert brief["deal_title"] == "Renewal"
            assert brief["customer_name"] == "Acme"

    def test_market_events_by_stage_and_impact(self):
        with self._client() as client:
            def ids(**params):
                response = client.get("/intelligence/market-events", params=params)
                assert response.status_code == 200
                return [event["event_id"] for event in response.json()]

            expected = {
                "Prospecting": [1, 4, 3],
                "Discovery": [2, 1, 5, 3],
                "Proposal": [2, 1, 4, 6],
                "Negotiation": [2, 4, 5, 6],
                "Closed Won": [2, 5, 3],
                "Closed Lost": [4, 6],
            }
            for stage, order in expected.items():
                assert ids(stage=stage, industry="SaaS") == [f"EVT-{n:03}" for n in order]
            assert ids(stage=" closed  WON ", min_impact=8) == ["EVT-002", "EVT-005"]
            assert ids(stage="Closed Lost", industry="Education") == ["EVT-004"]
            assert ids(stage="Unknown") == []
            assert ids() == [event.event_id for event in market_events_service.all_events()]

    def test_closed_deals_keep_their_outcome_and_offer_post_close_actions(self):
        with self._client() as client:
            for stage, keyword in [("Closed Won", "kickoff"), ("Closed Lost", "post-mortem")]:
                response = client.post("/agents/analyze", json={
                    "deal_id": 1, "deal_title": "Example", "customer_name": "Example",
                    "deal_stage": stage,
                })
                assert response.status_code == 200
                result = response.json()
                actions = result["merged_recommendations"]
                assert len(actions) == 1
                assert keyword in actions[0]["action"].lower()
                assert "stage" not in actions[0]["expected_impact"].lower()
                for agent in result["agent_results"]:
                    assert "next stage" not in agent["situation_assessment"].lower()
                    assert "early-stage" not in agent["situation_assessment"].lower()

    def test_dated_interactions_use_chronology_even_when_sent_out_of_order(self):
        earlier = {"type": "call", "id": 9, "summary": "Trial", "outcome": "failed",
                   "strategy": "Trial", "occurred_at": "2026-01-02T10:00:00+05:30"}
        later = {"type": "call", "id": 3, "summary": "Demo", "outcome": "worked",
                 "occurred_at": "2026-01-02T05:00:00Z"}
        with self._client() as client:
            for timeline in ([earlier, later], [later, earlier]):
                response = client.post("/agents/analyze", json={
                    "deal_id": 1, "deal_title": "Example", "customer_name": "Example",
                    "interactions": timeline,
                })
                assert response.status_code == 200
                assert not any("failed strategy" in r["action"]
                               for r in response.json()["merged_recommendations"])

    def test_distinct_long_concerns_survive_the_agent_api(self):
        prefix = "Does your platform integrate natively with "
        with self._client() as client:
            response = client.post("/agents/analyze", json={
                "deal_id": 1, "deal_title": "Example", "customer_name": "Example",
                "stakeholders": [
                    {"id": i, "name": "Sam", "role": role, "concern": prefix + tool}
                    for i, role, tool in [(1, "Support", "Zendesk"), (2, "Finance", "QuickBooks")]
                ],
            })
        assert response.status_code == 200
        actions = [r["action"] for r in response.json()["merged_recommendations"]]
        assert any("Zendesk" in a for a in actions)
        assert any("QuickBooks" in a for a in actions)

    def test_signals_route_filters_by_industry_even_for_profiles_without_signals(self):
        with self._client() as client:
            for industry, expected in [
                ("CRM / SaaS", ["SalesForce", "SalesForce"]),
                ("CRM / Marketing", ["HubSpot"]),
                ("CRM / SMB", ["Pipedrive"]),
                ("CRM / SMB-Mid Market", []),
            ]:
                response = client.get("/intelligence/signals", params={"industry": industry})
                assert response.status_code == 200
                assert [s["competitor"] for s in response.json()] == expected

    def test_intelligence_brief_route_returns_intelligence_score(self):
        with self._client() as client:
            resp = client.get(
                "/intelligence/brief/1",
                params={
                    "deal_id": 1,
                    "deal_title": "Nexora Enterprise Platform Deal",
                    "customer_name": "Nexora Technologies",
                    "customer_industry": "Enterprise Software",
                    "deal_stage": "Negotiation",
                    "deal_value": 2_400_000,
                    "risk_level": "MEDIUM",
                },
            )
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["intelligence_score"] == 91
        assert "external_pressure_score" not in payload
        assert "pressure_score" not in payload
        assert isinstance(payload["competitor_signals"], list)
        assert isinstance(payload["market_events"], list)

    def test_agents_analyze_route_returns_score_and_sorted_merged_recommendations(self):
        with self._client() as client:
            resp = client.post(
                "/agents/analyze",
                json={
                    "deal_id": 1,
                    "deal_title": "Nexora Enterprise Platform Deal",
                    "customer_name": "Nexora Technologies",
                    "customer_industry": "Enterprise Software",
                    "deal_stage": "Negotiation",
                    "deal_value": 2_400_000,
                    "risk_level": "MEDIUM",
                    "interactions": [
                        {
                            "id": 1,
                            "type": "call",
                            "summary": "Pricing pushback",
                            "sentiment": "negative",
                            "strategy": "Offer phased rollout",
                            "outcome": "failed",
                            "stakeholder_id": 0,
                        }
                    ],
                    "stakeholders": [
                        {
                            "id": 1,
                            "name": "Alex Chen",
                            "role": "CTO",
                            "concern": "security",
                        }
                    ],
                },
            )
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["intelligence_score"] == 91
        assert payload["intelligence_brief"]["intelligence_score"] == 91
        assert len(payload["merged_recommendations"]) >= 1
        order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        priorities = [r["priority"] for r in payload["merged_recommendations"]]
        assert [order[p] for p in priorities] == sorted([order[p] for p in priorities])
