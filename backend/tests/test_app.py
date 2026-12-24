import os, sys, tempfile
os.environ.update(JWT_SECRET="t" * 40, SIGNUP_CODE="code", ADMIN_EMAIL="a@x.com", DATABASE_URL=f"sqlite:///{tempfile.mkdtemp()}/t.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from fastapi.testclient import TestClient
import ai, main
c = TestClient(main.app)
T = {"subject": "Payment failed", "description": "Money deducted but order pending"}

def customer(email="c@x.com"):
    body = {"name": "C", "email": email, "password": "password1"}
    r = c.post("/auth/register", json=body)
    if r.status_code == 409: r = c.post("/auth/login", json=body)
    return {"Authorization": "Bearer " + r.json()["token"]}

def test_flow(monkeypatch):
    r = c.post("/auth/register", json={"name": "A", "email": "a@x.com", "password": "password1", "code": "code"})
    h = {"Authorization": "Bearer " + r.json()["token"]}
    assert c.get("/tickets").status_code == 401
    monkeypatch.setattr(ai, "analyze", lambda _: None)  # AI down
    assert c.post("/my/tickets", json=T, headers=customer()).status_code == 200
    monkeypatch.setattr(ai, "analyze", lambda _: dict(category="Payment", sentiment="Negative", urgency="Low", entities={}, confidence=.9, reason="r", issue="payment pending"))
    c.post("/my/tickets", json=T, headers=customer())
    t = max(c.get("/tickets", headers=h).json(), key=lambda t: t["id"])
    assert (t["department"], t["priority"], t["agent_id"]) == ("Payment Support", "Medium", 1)
    assert c.post("/admin/sla-policies", json={"sla": {"High": [2, 6]}}, headers=h).json()["High"] == [2, 6]
    c.put(f"/tickets/{t['id']}/draft", json={"message": "hi"}, headers=h)
    assert c.delete(f"/tickets/{t['id']}/draft", headers=h).json()["draft"] == ""
    assert c.get("/analytics/overview", headers=h).status_code == 200

def test_bad_ai_output(monkeypatch):
    monkeypatch.setattr(ai, "ask", lambda *a, **k: "not json")
    assert ai.analyze("x") is None

def auth(email):
    r = c.post("/auth/register", json={"name": "B", "email": email, "password": "password1", "code": "code"})
    return {"Authorization": "Bearer " + r.json()["token"]}

def test_access_and_validation():
    bad = {"name": "B", "email": "z@x.com", "password": "password1", "code": "nope"}
    assert c.post("/auth/register", json=bad).status_code == 403
    assert c.get("/analytics/overview").status_code == 401
    assert c.post("/my/tickets", json={**T, "subject": ""}, headers=customer()).status_code == 422

def test_sla_routing_and_history(monkeypatch):
    h = auth("b@x.com")
    monkeypatch.setattr(ai, "analyze", lambda _: None)
    ref = c.post("/my/tickets", json=T, headers=customer()).json()["ref"]
    t = next(x for x in c.get("/tickets", headers=h).json() if x["ref"] == ref)
    c.post("/admin/routing-rules", json={"routing": {"Delivery": "Shipping"}}, headers=auth_admin())
    t = c.patch(f"/tickets/{t['id']}", json={"category": "Delivery"}, headers=h).json()
    assert t["department"] == "Shipping"
    with main.Session.begin() as s:
        x = s.get(main.Ticket, t["id"]); x.response_due = x.resolution_due = x.created_at
    main.escalate()
    assert next(x for x in c.get("/sla/monitor", headers=h).json() if x["ref"] == ref)["breached"]
    c.post(f"/tickets/{t['id']}/responses", json={"message": "On it"}, headers=h)
    assert c.get("/my/tickets", headers=customer()).json()[0]["messages"] == [{"mine": False, "text": "On it"}]
    with main.Session() as s:
        assert s.query(main.Response).count() and s.query(main.Assignment).count()

def auth_admin():
    r = c.post("/auth/login", json={"email": "a@x.com", "password": "password1"})
    return {"Authorization": "Bearer " + r.json()["token"]}

def test_roles():
    cu, agent = customer("d@x.com"), auth("e@x.com")
    assert c.get("/tickets", headers=cu).status_code == 403
    assert c.get("/admin/settings", headers=agent).status_code == 403
    assert c.get("/admin/settings", headers=auth_admin()).status_code == 200
    assert c.get("/my/tickets", headers=cu).json() == []

def test_follow_up(monkeypatch):
    monkeypatch.setattr(ai, "analyze", lambda _: None)
    cu, h = customer("f@x.com"), auth_admin()
    ref = c.post("/my/tickets", json=T, headers=cu).json()["ref"]
    i = next(x["id"] for x in c.get("/tickets", headers=h).json() if x["ref"] == ref)
    c.patch(f"/tickets/{i}", json={"status": "Resolved"}, headers=h)
    url, msg = f"/my/tickets/{ref}/messages", {"message": "Still broken"}
    assert c.post(url, json=msg, headers=customer("g@x.com")).status_code == 404
    assert c.post(url, json=msg, headers=cu).json()["status"] == "Open"
