import os, sys, tempfile
os.environ.update(JWT_SECRET="t" * 40, SIGNUP_CODE="code", DATABASE_URL=f"sqlite:///{tempfile.mkdtemp()}/t.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from fastapi.testclient import TestClient
import ai, main
c = TestClient(main.app)
T = {"email": "a@b.com", "subject": "Payment failed", "description": "Money deducted but order pending"}

def test_flow(monkeypatch):
    r = c.post("/auth/register", json={"name": "A", "email": "a@x.com", "password": "password1", "code": "code"})
    h = {"Authorization": "Bearer " + r.json()["token"]}
    assert c.get("/tickets").status_code == 401
    monkeypatch.setattr(ai, "analyze", lambda _: None)  # AI down
    assert c.post("/public/tickets", json=T).status_code == 200
    monkeypatch.setattr(ai, "analyze", lambda _: dict(category="Payment", sentiment="Negative", urgency="Low", entities={}, confidence=.9, reason="r", issue="payment pending"))
    c.post("/public/tickets", json=T)
    t = max(c.get("/tickets", headers=h).json(), key=lambda t: t["id"])
    assert (t["department"], t["priority"], t["agent_id"]) == ("Payment Support", "Medium", 1)
    assert c.post("/admin/sla-policies", json={"sla": {"High": [2, 6]}}, headers=h).json()["High"] == [2, 6]
    c.put(f"/tickets/{t['id']}/draft", json={"message": "hi"}, headers=h)
    assert c.delete(f"/tickets/{t['id']}/draft", headers=h).json()["draft"] == ""
    assert c.get("/analytics/overview", headers=h).status_code == 200

def test_bad_ai_output(monkeypatch):
    monkeypatch.setattr(ai, "ask", lambda *a, **k: "not json")
    assert ai.analyze("x") is None
