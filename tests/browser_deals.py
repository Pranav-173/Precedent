"""Optional Chromium checks for the production build, using only local fixtures."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
ORIGIN = "http://127.0.0.1:5173"


def run(page):
    errors = []
    pending_lists = []
    pending_saves = []
    pending_briefs = []
    interactions = []
    timeline_calls = brief_calls = 0
    deal = {"id": 2, "title": "Renewal", "customer": {"name": "Acme"}, "value": 10000,
            "stage": "Discovery", "risk_level": "LOW", "deal_score": 60, "stakeholders": []}
    headers = {"Access-Control-Allow-Origin": ORIGIN, "Access-Control-Allow-Headers": "content-type"}

    def respond(route):
        nonlocal timeline_calls, brief_calls
        request = route.request
        path = urlsplit(request.url).path
        if request.url.startswith(ORIGIN + "/"):
            asset = path.lstrip("/") if path.startswith("/assets/") else "index.html"
            route.fulfill(path=DIST / asset)
        elif request.method == "OPTIONS":
            route.fulfill(status=204, headers=headers)
        elif path == "/deals":
            pending_lists.append(route)
        elif path == "/deal":
            pending_saves.append(route)
        elif path == "/deal/2":
            route.fulfill(json=deal, headers=headers)
        elif path == "/timeline/2":
            timeline_calls += 1
            if timeline_calls <= 2:
                route.fulfill(json={"detail": "Offline"}, status=503, headers=headers)
            else:
                route.fulfill(json=interactions, headers=headers)
        elif path == "/interaction":
            saved = {**request.post_data_json, "id": 1, "occurred_at": "2026-01-01T00:00:00Z"}
            interactions.append(saved)
            route.fulfill(json=saved, status=201, headers=headers)
        elif path == "/intelligence/brief/2":
            brief_calls += 1
            if brief_calls == 2:
                pending_briefs.append(route)
            else:
                route.fulfill(json={"intelligence_score": 61 if brief_calls == 1 else 81}, headers=headers)
        else:
            route.abort()

    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", respond)
    page.goto(ORIGIN)
    page.locator('[name="customer_name"]').fill("Acme")
    page.locator('[name="title"]').fill("Renewal")
    score = page.locator('[name="deal_score"]')
    score.fill("")
    create = page.get_by_role("button", name="Create Deal")
    with page.expect_request(lambda req: req.method == "POST" and req.url.endswith("/deal")):
        create.click()
    save = pending_saves.pop()
    assert "deal_score" not in save.request.post_data_json
    save.fulfill(json=deal, status=201, headers=headers)
    card = page.get_by_role("link", name="Renewal")
    expect(card).to_be_visible()
    expect(card).to_contain_text("$10,000")
    expect(score).to_have_value("50")
    pending_lists.pop().fulfill(json=[{**deal, "id": 1, "title": "Pilot"}], headers=headers)
    expect(page.get_by_role("link", name="Pilot")).to_be_visible()
    expect(card).to_have_count(1)

    page.locator('[name="customer_name"]').fill("Acme")
    title = page.locator('[name="title"]')
    title.fill("Expansion")
    page.locator('[name="value"]').fill("1500.50")
    score.fill("0")
    with page.expect_request(lambda req: req.method == "POST" and req.url.endswith("/deal")):
        create.click()
    title.fill("Next draft")
    save = pending_saves.pop()
    assert save.request.post_data_json["value"] == 1500.50
    assert save.request.post_data_json["deal_score"] == 0
    save.fulfill(json={**deal, "id": 3, "title": "Expansion", "value": 1500.50, "deal_score": 0},
                 status=201, headers=headers)
    expect(page.get_by_role("link", name="Expansion")).to_be_visible()
    expect(title).to_have_value("Next draft")
    expect(score).to_have_value("0")

    card.click()
    for _ in range(2):
        page.get_by_role("button", name="Retry", exact=True).click()
    expect(page.get_by_text("61/100", exact=True).first).to_be_visible()
    assert brief_calls == 1
    with page.expect_request(lambda req: "/intelligence/brief/2" in req.url):
        page.get_by_role("button", name="Refresh", exact=True).click()
    page.locator("textarea[name=summary]").fill("Confirmed renewal")
    page.get_by_role("button", name="Add interaction", exact=True).click()
    pressure = page.locator(".dp-stat strong").last
    expect(pressure).to_have_text("81/100")
    with page.expect_response(lambda res: "/intelligence/brief/2" in res.url) as delayed:
        pending_briefs.pop().fulfill(json={"intelligence_score": 23}, headers=headers)
    assert delayed.value.json() == {"intelligence_score": 23}
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    expect(pressure).to_have_text("81/100")
    assert brief_calls == 3
    assert not errors, errors


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            run(browser.new_page())
        finally:
            browser.close()
