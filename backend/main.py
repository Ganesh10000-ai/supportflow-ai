import os, secrets, hashlib, hmac, asyncio
from collections import Counter
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Literal
import jwt
from fastapi import FastAPI, Depends, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import select
import ai
from db import Session, User, Ticket, Event, now

SECRET = os.environ["JWT_SECRET"]
SIGNUP_CODE = os.environ["SIGNUP_CODE"]
SLA = {"Critical": (1, 4), "High": (4, 24), "Medium": (8, 48), "Low": (24, 72)}  # hours
DEPT = {"Payment": "Payment Support", "Technical": "Tech Support", "Delivery": "Logistics", "Account": "Account Support"}
CLOSED = ("Resolved", "Closed")

def escalate():
    with Session.begin() as s:
        for t in s.scalars(select(Ticket).where(Ticket.status.not_in(CLOSED), Ticket.escalated == False)):
            if now() > t.resolution_due or (not t.responded_at and now() > t.response_due):
                t.escalated = True
                s.add(Event(ticket_id=t.id, actor="system", kind="sla", text="SLA breached, escalated"))

@asynccontextmanager
async def life(_):
    async def loop():
        while True:
            try: await asyncio.to_thread(escalate)
            except Exception as e: print(e)
            await asyncio.sleep(60)
    task = asyncio.create_task(loop())
    yield
    task.cancel()

app = FastAPI(lifespan=life)
app.add_middleware(CORSMiddleware, allow_origins=[os.getenv("FRONTEND_URL", "http://localhost:5173")], allow_methods=["*"], allow_headers=["*"])

def db():
    with Session() as s: yield s

def me(authorization: str = Header(""), s=Depends(db)):
    try: uid = int(jwt.decode(authorization.removeprefix("Bearer "), SECRET, algorithms=["HS256"])["sub"])
    except Exception: raise HTTPException(401, "Please log in")
    u = s.get(User, uid)
    if not u: raise HTTPException(401, "Please log in")
    return u

row = lambda o: {c.name: getattr(o, c.name) for c in o.__table__.columns}
pw = lambda p, salt: hashlib.scrypt(p.encode(), salt=salt, n=2**14, r=8, p=1).hex()
def token(u):
    return {"token": jwt.encode({"sub": str(u.id), "exp": now() + timedelta(hours=12)}, SECRET), "name": u.name}

class Login(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=100)
class Register(Login):
    name: str
    code: str
class NewTicket(BaseModel):
    email: str = Field(pattern=r".+@.+\..+")
    subject: str = Field(min_length=3, max_length=150)
    description: str = Field(min_length=10, max_length=4000)
class Patch(BaseModel):
    status: Literal["Open", "In Progress", "Waiting for Customer", "Resolved", "Closed"] | None = None
    category: Literal["Payment", "Technical", "Delivery", "Account", "Other"] | None = None
    priority: Literal["Low", "Medium", "High", "Critical"] | None = None
    agent_id: int | None = None
class Reply(BaseModel):
    message: str = Field(min_length=1, max_length=4000)

@app.post("/auth/register")
def register(d: Register, s=Depends(db)):
    if not hmac.compare_digest(d.code.encode(), SIGNUP_CODE.encode()): raise HTTPException(403, "Wrong signup code")
    if s.scalar(select(User).where(User.email == d.email.lower())): raise HTTPException(409, "Email already registered")
    salt = secrets.token_bytes(16)
    u = User(name=d.name, email=d.email.lower(), password_hash=salt.hex() + ":" + pw(d.password, salt))
    s.add(u); s.commit()
    return token(u)

@app.post("/auth/login")
def login(d: Login, s=Depends(db)):
    u = s.scalar(select(User).where(User.email == d.email.lower()))
    if u:
        salt, h = u.password_hash.split(":")
        if hmac.compare_digest(h, pw(d.password, bytes.fromhex(salt))): return token(u)
    raise HTTPException(401, "Wrong email or password")

def set_due(t):
    a, b = SLA[t.priority]
    t.response_due, t.resolution_due = t.created_at + timedelta(hours=a), t.created_at + timedelta(hours=b)

def run_ai(t, s):
    text = f"{t.subject}\n{t.description}"
    result = ai.analyze(text)  # no write transaction is open here
    if result:
        t.analysis, t.category, t.priority = result, result["category"], result["urgency"]
        if t.category == "Payment" and t.priority == "Low": t.priority = "Medium"
        t.department = DEPT.get(t.category, "General Support")
        set_due(t)
    s.add(Event(ticket_id=t.id, actor="system", kind="ai", text=f"Routed to {t.department}, {t.priority}" if result else "AI unavailable, triage manually"))
    s.commit()

@app.post("/public/tickets")
def create(d: NewTicket, s=Depends(db)):
    t = Ticket(ref="TKT-" + secrets.token_hex(6).upper(), created_at=now(), priority="Medium", **d.model_dump())
    set_due(t); s.add(t); s.commit()
    run_ai(t, s)
    return {"ref": t.ref}

@app.get("/public/tickets/{ref}")
def track(ref: str, s=Depends(db)):
    t = s.scalar(select(Ticket).where(Ticket.ref == ref))
    if not t: raise HTTPException(404, "Ticket not found")
    q = select(Event.text).where(Event.ticket_id == t.id, Event.kind == "reply")
    return {"status": t.status, "replies": list(s.scalars(q))}

def get(i, s):
    t = s.get(Ticket, i)
    if not t: raise HTTPException(404, "Ticket not found")
    return t

@app.get("/tickets")
def tickets(q: str = "", status: str = "", u=Depends(me), s=Depends(db)):
    stmt = select(Ticket).order_by(Ticket.escalated.desc(), Ticket.resolution_due)
    if q: stmt = stmt.where(Ticket.subject.icontains(q) | Ticket.ref.icontains(q))
    if status: stmt = stmt.where(Ticket.status == status)
    return [row(t) for t in s.scalars(stmt)]

@app.get("/agents")
def agents(u=Depends(me), s=Depends(db)):
    return [{"id": a.id, "name": a.name} for a in s.scalars(select(User))]

@app.get("/tickets/{i}/activity")
def activity(i: int, u=Depends(me), s=Depends(db)):
    return [row(e) for e in s.scalars(select(Event).where(Event.ticket_id == i).order_by(Event.id))]

@app.patch("/tickets/{i}")
def update(i: int, d: Patch, u=Depends(me), s=Depends(db)):
    t = get(i, s)
    for k, v in d.model_dump(exclude_unset=True).items():
        if v is None and k != "agent_id": continue
        if k == "agent_id" and v is not None and not s.get(User, v): raise HTTPException(422, "Unknown agent")
        old = getattr(t, k)
        if old == v: continue
        setattr(t, k, v)
        s.add(Event(ticket_id=i, actor=u.name, kind="change", text=f"{k}: {old} → {v}"))
        if k == "category": t.department = DEPT.get(v, "General Support")
        if k == "priority": set_due(t)
        if k == "status": t.resolved_at = (t.resolved_at or now()) if v in CLOSED else None
    s.commit()
    return row(t)

@app.post("/tickets/{i}/analyze")
def reanalyze(i: int, u=Depends(me), s=Depends(db)):
    t = get(i, s); run_ai(t, s); return row(t)

@app.post("/tickets/{i}/draft-response")
def make_draft(i: int, u=Depends(me), s=Depends(db)):
    t = get(i, s)
    try: t.draft = ai.draft(f"{t.subject}\n{t.description}")
    except Exception: raise HTTPException(503, "AI unavailable. Write the reply yourself.")
    s.commit()
    return row(t)

@app.post("/tickets/{i}/responses")
def reply(i: int, d: Reply, u=Depends(me), s=Depends(db)):
    t = get(i, s)
    t.responded_at, t.draft = t.responded_at or now(), ""
    s.add(Event(ticket_id=i, actor=u.name, kind="reply", text=d.message))
    s.commit()
    return row(t)

@app.get("/analytics/overview")
def stats(u=Depends(me), s=Depends(db)):
    ts = list(s.scalars(select(Ticket)))
    names = {a.id: a.name for a in s.scalars(select(User))}
    done = [t for t in ts if t.resolved_at]
    ok = sum(t.resolved_at <= t.resolution_due for t in done)
    chart = lambda c: [{"name": k, "count": v} for k, v in Counter(c).items()]
    return {
        "total": len(ts), "open": sum(t.status not in CLOSED for t in ts),
        "sla": round(100 * ok / len(done)) if done else None,
        "hours": round(sum((t.resolved_at - t.created_at).total_seconds() for t in done) / 3600 / len(done), 1) if done else None,
        "Department": chart(t.department for t in ts), "Category": chart(t.category for t in ts), "Priority": chart(t.priority for t in ts),
        "Sentiment": chart(t.analysis["sentiment"] for t in ts if t.analysis),
        "Workload": chart(names.get(t.agent_id, "Unassigned") for t in ts if t.status not in CLOSED),
    }
