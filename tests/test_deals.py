"""
Tests for Phase 1 Deal Management API.
Run from repo root: pytest tests/test_deals.py -v
"""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.main import app

# ── In-memory SQLite: use StaticPool to share one connection across threads ───

@pytest.fixture
def client():
    """Return a TestClient wired to an isolated in-memory DB."""
    from backend.app.models import db_models  # noqa: F401

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


# ── Helper ─────────────────────────────────────────────────────────────────────

def create_sample_deal(client, stage="Prospecting"):
    return client.post("/deal", json={
        "customer_name": "Acme Corp",
        "customer_industry": "SaaS",
        "title": "Acme Enterprise Deal",
        "value": 500000,
        "stage": stage,
        "deal_score": 60,
        "risk_level": "LOW",
    })


# ── Health ─────────────────────────────────────────────────────────────────────

def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


# ── Deal CRUD ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("number", ["1e309", "-1e309", "NaN", "Infinity"])
def test_nonfinite_numbers_return_serializable_validation_errors(client, number):
    # Use raw JSON so the HTTP client does not round or reject the input first.
    for path, field, prefix in [
        ("/deal", "value", '{"customer_name":"Acme","title":"Pilot","value":'),
        ("/agents/analyze", "deal_value",
         '{"customer_name":"Acme","deal_title":"Pilot","deal_id":1,"deal_value":'),
    ]:
        response = client.post(path, content=prefix + number + "}",
                               headers={"Content-Type": "application/json"})
        assert response.status_code == 422
        error = response.json()["detail"][0]
        assert error["loc"] == ["body", field]
        assert error["type"] == "finite_number"
    assert client.get("/deals").json() == []


@pytest.mark.parametrize("flag", [True, False])
def test_boolean_deal_amounts_and_scores_are_rejected(client, flag):
    fields = {"customer_name": "Acme", "title": "Renewal"}
    for field in ("value", "deal_score"):
        response = client.post("/deal", json={**fields, field: flag})
        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"][-1] == field
    assert client.get("/deals").json() == []
    deal = client.post("/deal", json=dict(fields, value=1500.50, deal_score=0)).json()
    assert deal["value"] == 1500.50
    assert client.patch(f"/deal/{deal['id']}", json={"deal_score": flag}).status_code == 422
    assert client.get(f"/deal/{deal['id']}").json()["deal_score"] == 0
    analysis = {"deal_id": deal["id"], "deal_title": "Renewal", "customer_name": "Acme"}
    assert client.post("/agents/analyze", json=dict(analysis, deal_value=flag)).status_code == 422


@pytest.mark.parametrize("field, invalid", [
    ("type", "misspelled"), ("sentiment", "Negative"), ("outcome", "failed "),
])
def test_interaction_and_analysis_share_label_validation(client, field, invalid):
    deal_id = create_sample_deal(client).json()["id"]
    item = {"type": "call", "sentiment": "negative", "outcome": "failed",
            "summary": "No go", "strategy": "Trial"}
    analysis = {"deal_id": deal_id, "deal_title": "Pilot", "customer_name": "Acme",
                "deal_stage": "Discovery"}
    bad = {**item, field: invalid}
    stored = client.post("/interaction", json=dict(bad, deal_id=deal_id))
    direct = client.post("/agents/analyze", json=dict(analysis, interactions=[dict(bad, id=1)]))
    for response in (stored, direct):
        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"][-1] == field
    assert client.get(f"/timeline/{deal_id}").json() == []


def test_canonical_labels_still_trigger_risk_and_strategy_advice(client):
    item = {"id": 1, "type": "call", "sentiment": "negative", "outcome": "failed",
            "summary": "No go", "strategy": "Trial"}
    response = client.post("/agents/analyze", json={
        "deal_id": 1, "deal_title": "Pilot", "customer_name": "Acme",
        "deal_stage": "Discovery", "interactions": [item],
    })
    assert response.status_code == 200
    result = response.json()
    assert any("negative interaction" in risk for risk in result["all_risks"])
    assert any("failed strategy" in rec["action"] for agent in result["agent_results"]
               for rec in agent["recommendations"])


def test_create_deal(client):
    resp = create_sample_deal(client)
    assert resp.status_code == 201
    data = resp.json()
    assert data["title"] == "Acme Enterprise Deal"
    assert data["customer"]["name"] == "Acme Corp"
    assert data["stage"] == "Prospecting"
    assert data["deal_score"] == 60
    assert data["risk_level"] == "LOW"
    assert data["interaction_count"] == 0


def test_deal_fills_an_empty_industry_and_reports_a_conflict(client):
    payload = {"customer_name": "Acme", "title": "Pilot", "customer_industry": "  "}
    first = client.post("/deal", json=payload).json()
    response = client.post("/deal", json={**payload, "title": "Renewal",
                                          "customer_industry": " Healthcare "})
    assert response.status_code == 201
    assert response.json()["customer"]["id"] == first["customer"]["id"]
    assert response.json()["customer"]["industry"] == "Healthcare"
    assert client.post("/deal", json={**payload, "customer_industry": "healthcare"}).status_code == 201
    conflict = client.post("/deal", json={**payload, "customer_industry": "Finance"})
    assert conflict.status_code == 409
    assert "industry" in conflict.json()["detail"]
    assert len(client.get("/deals").json()) == 3
    assert client.get(f"/deal/{first['id']}").json()["customer"]["industry"] == "Healthcare"


def test_create_deal_reuses_existing_customer(client):
    create_sample_deal(client)
    resp = client.post("/deal", json={
        "customer_name": "Acme Corp",
        "title": "Second Deal",
        "value": 100000,
        "stage": "Discovery",
    })
    assert resp.status_code == 201
    assert resp.json()["customer"]["name"] == "Acme Corp"


@pytest.mark.parametrize("field", ["customer_name", "title"])
@pytest.mark.parametrize("blank", ["", "  \t\n", "\u00a0"])
def test_create_deal_rejects_blank_required_text(client, field, blank):
    payload = {"customer_name": "Acme", "title": "Renewal", field: blank}
    assert client.post("/deal", json=payload).status_code == 422
    assert client.get("/deals").json() == []


def test_required_text_is_trimmed_before_customer_lookup_and_storage(client):
    existing = create_sample_deal(client).json()
    deal = client.post("/deal", json={
        "customer_name": "  Acme Corp\t", "title": "  New order  ",
    }).json()
    assert deal["customer"]["id"] == existing["customer"]["id"]
    assert deal["title"] == "New order"
    response = client.post("/interaction", json={
        "deal_id": deal["id"], "type": "note", "summary": "  Line one\nLine two\t",
    })
    assert response.status_code == 201
    assert response.json()["summary"] == "Line one\nLine two"


@pytest.mark.parametrize("blank", ["", " \t\n", "\u00a0"])
def test_create_interaction_rejects_blank_summary(client, blank):
    deal_id = create_sample_deal(client).json()["id"]
    response = client.post("/interaction", json={
        "deal_id": deal_id, "type": "note", "summary": blank,
    })
    assert response.status_code == 422
    assert client.get(f"/timeline/{deal_id}").json() == []


def test_create_deal_invalid_stage(client):
    resp = client.post("/deal", json={
        "customer_name": "X",
        "title": "Bad Stage Deal",
        "value": 0,
        "stage": "FakeStage",
    })
    assert resp.status_code == 422


def test_create_deal_invalid_risk(client):
    resp = client.post("/deal", json={
        "customer_name": "X",
        "title": "Bad Risk Deal",
        "value": 0,
        "stage": "Prospecting",
        "risk_level": "VERY_HIGH",
    })
    assert resp.status_code == 422


def test_list_deals_empty(client):
    resp = client.get("/deals")
    assert resp.status_code == 200
    assert resp.json() == []


def test_list_deals(client):
    create_sample_deal(client)
    create_sample_deal(client)
    resp = client.get("/deals")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


def test_get_deal(client):
    deal_id = create_sample_deal(client).json()["id"]
    resp = client.get(f"/deal/{deal_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == deal_id
    assert data["customer"]["name"] == "Acme Corp"
    assert "stakeholders" in data
    assert "interaction_count" in data


def test_get_deal_not_found(client):
    resp = client.get("/deal/9999")
    assert resp.status_code == 404


def test_patch_deal_stage(client):
    deal_id = create_sample_deal(client).json()["id"]
    resp = client.patch(f"/deal/{deal_id}", json={"stage": "Negotiation"})
    assert resp.status_code == 200
    assert resp.json()["stage"] == "Negotiation"


def test_patch_deal_score_and_risk(client):
    deal_id = create_sample_deal(client).json()["id"]
    resp = client.patch(f"/deal/{deal_id}", json={"deal_score": 90, "risk_level": "HIGH"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["deal_score"] == 90
    assert data["risk_level"] == "HIGH"


def test_patch_deal_invalid_stage(client):
    deal_id = create_sample_deal(client).json()["id"]
    resp = client.patch(f"/deal/{deal_id}", json={"stage": "NotReal"})
    assert resp.status_code == 422


def test_patch_deal_not_found(client):
    resp = client.patch("/deal/9999", json={"stage": "Discovery"})
    assert resp.status_code == 404


# ── Interaction ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("invalid", [True, False, 0, -1, 2**63, "9223372036854775808"])
def test_invalid_identifiers_cannot_target_a_real_deal(client, invalid):
    deal_id = create_sample_deal(client).json()["id"]
    event = {"type": "call", "summary": "Discuss renewal"}
    assert client.post("/interaction", json=dict(event, deal_id=invalid)).status_code == 422
    assert client.post("/interaction", json=dict(
        event, deal_id=deal_id, stakeholder_id=invalid,
    )).status_code == 422
    assert client.get(f"/timeline/{deal_id}").json() == []
    analysis = {"deal_id": invalid, "deal_title": "Renewal", "customer_name": "Acme"}
    assert client.post("/agents/analyze", json=analysis).status_code == 422


@pytest.mark.parametrize("invalid", [0, -1, 2**63])
def test_invalid_deal_paths_fail_validation(client, invalid):
    for path in ("deal", "timeline", "intelligence/brief"):
        assert client.get(f"/{path}/{invalid}").status_code == 422
    assert client.patch(f"/deal/{invalid}", json={"deal_score": 30}).status_code == 422


def test_largest_database_key_is_valid_but_missing(client):
    maximum = 2**63 - 1
    assert client.get(f"/deal/{maximum}").status_code == 404
    assert client.get(f"/timeline/{maximum}").status_code == 404
    event = {"type": "call", "summary": "Discuss renewal", "deal_id": maximum}
    assert client.post("/interaction", json=event).status_code == 404


def test_create_interaction(client):
    deal_id = create_sample_deal(client).json()["id"]
    resp = client.post("/interaction", json={
        "deal_id": deal_id,
        "type": "call",
        "summary": "Had a productive call about security requirements.",
        "sentiment": "positive",
        "strategy": "Follow up with SOC2 docs.",
        "outcome": "worked",
    })
    assert resp.status_code == 201
    data = resp.json()
    assert data["deal_id"] == deal_id
    assert data["type"] == "call"
    assert data["sentiment"] == "positive"
    assert data["outcome"] == "worked"


def test_create_interaction_invalid_type(client):
    deal_id = create_sample_deal(client).json()["id"]
    resp = client.post("/interaction", json={
        "deal_id": deal_id,
        "type": "smoke_signal",
        "summary": "Smoke signals are not a valid type.",
        "sentiment": "neutral",
    })
    assert resp.status_code == 422


def test_create_interaction_invalid_sentiment(client):
    deal_id = create_sample_deal(client).json()["id"]
    resp = client.post("/interaction", json={
        "deal_id": deal_id,
        "type": "call",
        "summary": "Test",
        "sentiment": "meh",
    })
    assert resp.status_code == 422


def test_create_interaction_deal_not_found(client):
    resp = client.post("/interaction", json={
        "deal_id": 9999,
        "type": "call",
        "summary": "No such deal.",
        "sentiment": "neutral",
    })
    assert resp.status_code == 404


# ── Timeline ───────────────────────────────────────────────────────────────────

def test_timeline_empty(client):
    deal_id = create_sample_deal(client).json()["id"]
    resp = client.get(f"/timeline/{deal_id}")
    assert resp.status_code == 200
    assert resp.json() == []


def test_timeline_returns_newest_first(client):
    deal_id = create_sample_deal(client).json()["id"]

    for summary in ["first", "second", "third"]:
        client.post("/interaction", json={
            "deal_id": deal_id,
            "type": "note",
            "summary": summary,
            "sentiment": "neutral",
        })

    resp = client.get(f"/timeline/{deal_id}")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 3
    # newest first (by occurred_at)
    dates = [item["occurred_at"] for item in items]
    assert dates == sorted(dates, reverse=True)


def test_equal_instants_use_most_recently_recorded_outcome(client):
    deal_id = create_sample_deal(client).json()["id"]
    for when, outcome in [("2026-01-01T05:30:00+05:30", "failed"),
                          ("2026-01-01T00:00:00Z", "worked")]:
        response = client.post("/interaction", json={
            "deal_id": deal_id, "summary": outcome, "type": "call",
            "strategy": "Trial", "outcome": outcome, "occurred_at": when,
        })
        assert response.status_code == 201
    timeline = client.get(f"/timeline/{deal_id}").json()
    assert [item["outcome"] for item in timeline] == ["worked", "failed"]
    for entries in (timeline, timeline[::-1]):
        result = client.post("/agents/analyze", json={
            "deal_id": deal_id, "deal_title": "Pilot", "customer_name": "Acme",
            "interactions": entries,
        })
        assert result.status_code == 200
        assert not any("failed strategy" in rec["action"].lower()
                       for rec in result.json()["merged_recommendations"])


def test_timeline_preserves_instants_for_analysis(client):
    deal_id = create_sample_deal(client).json()["id"]
    for summary, when, hour, outcome in [
        ("First", "2026-12-01T10:30:00+05:30", 5, "failed"),
        ("Latest", "2026-12-01T02:00:00-04:00", 6, "worked"),
        ("Oldest", "2026-12-01T04:00:00", 4, "neutral"),
    ]:
        response = client.post("/interaction", json={
            "deal_id": deal_id, "summary": summary, "type": "call",
            "strategy": "New pricing", "outcome": outcome, "occurred_at": when,
        })
        assert response.status_code == 201
        timestamp = response.json()["occurred_at"]
        assert datetime.fromisoformat(timestamp.replace("Z", "+00:00")) == datetime(
            2026, 12, 1, hour, tzinfo=timezone.utc
        )

    timeline = client.get(f"/timeline/{deal_id}").json()
    assert [entry["summary"] for entry in timeline] == ["Latest", "First", "Oldest"]
    analysis = client.post("/agents/analyze", json={
        "deal_id": deal_id, "customer_name": "Acme Corp",
        "deal_title": "Acme Enterprise Deal", "interactions": timeline,
    })
    assert analysis.status_code == 200
    actions = analysis.json()["merged_recommendations"]
    assert all("failed strategy" not in rec["action"].lower() for rec in actions)


def test_timeline_deal_not_found(client):
    resp = client.get("/timeline/9999")
    assert resp.status_code == 404


def test_interaction_count_updates(client):
    deal_id = create_sample_deal(client).json()["id"]
    assert client.get(f"/deal/{deal_id}").json()["interaction_count"] == 0

    client.post("/interaction", json={
        "deal_id": deal_id,
        "type": "email",
        "summary": "Sent proposal.",
        "sentiment": "neutral",
    })
    assert client.get(f"/deal/{deal_id}").json()["interaction_count"] == 1
