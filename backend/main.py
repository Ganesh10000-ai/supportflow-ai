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
from db import Session, User, Ticket, Event, Setting, Department, AIAnalysis, Assignment, Response, CustomerAccount, Owner, now

SECRET = os.environ["JWT_SECRET"]
SIGNUP_CODE = os.environ["SIGNUP_CODE"]
SLA = {"Critical": (1, 4), "High": (4, 24), "Medium": (8, 48), "Low": (24, 72)}  # hours
DEPT = {"Payment": "Payment Support", "Technical": "Tech Support", "Delivery": "Logistics", "Account": "Account Support"}
CLOSED = ("Resolved", "Closed")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").lower()
STAFF = select(User.id).where(User.id.not_in(select(CustomerAccount.user_id)))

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

def role(u, s):
    if s.get(CustomerAccount, u.id): return "customer"
    return "admin" if u.email == ADMIN_EMAIL else "agent"

def staff(u=Depends(me), s=Depends(db)):
    if role(u, s) == "customer": raise HTTPException(403, "Support staff only")
    return u

def admin(u=Depends(me), s=Depends(db)):
    if role(u, s) != "admin": raise HTTPException(403, "Admins only")
    return u

row = lambda o: {c.name: getattr(o, c.name) for c in o.__table__.columns}
pw = lambda p, salt: hashlib.scrypt(p.encode(), salt=salt, n=2**14, r=8, p=1).hex()
def token(u, s):
    return {"token": jwt.encode({"sub": str(u.id), "exp": now() + timedelta(hours=12)}, SECRET), "name": u.name, "role": role(u, s)}

class Login(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=100)
class Register(Login):
    name: str
    code: str = ""
class NewTicket(BaseModel):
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
    is_staff = bool(d.code)
    if d.email.lower() == ADMIN_EMAIL and not is_staff: raise HTTPException(403, "This email needs the signup code")
    if is_staff and not hmac.compare_digest(d.code.encode(), SIGNUP_CODE.encode()): raise HTTPException(403, "Wrong signup code")
    if s.scalar(select(User).where(User.email == d.email.lower())): raise HTTPException(409, "Email already registered")
    salt = secrets.token_bytes(16)
    u = User(name=d.name, email=d.email.lower(), password_hash=salt.hex() + ":" + pw(d.password, salt))
    s.add(u); s.flush()
    if not is_staff: s.add(CustomerAccount(user_id=u.id))
    s.commit()
    return token(u, s)

@app.post("/auth/login")
def login(d: Login, s=Depends(db)):
    u = s.scalar(select(User).where(User.email == d.email.lower()))
    if u:
        salt, h = u.password_hash.split(":")
        if hmac.compare_digest(h, pw(d.password, bytes.fromhex(salt))): return token(u, s)
    raise HTTPException(401, "Wrong email or password")

def setting(s, key):
    row_ = s.get(Setting, key)
    return {**(SLA if key == "sla" else DEPT), **(row_.value if row_ else {})}

def log(s, t, actor, kind, text):
    s.add(Event(ticket_id=t.id, actor=actor, kind=kind, text=text))

def auto_assign(s, t):
    load = Counter(s.scalars(select(Ticket.agent_id).where(Ticket.status.not_in(CLOSED))))
    ids = list(s.scalars(STAFF))
    if ids and not t.agent_id:
        t.agent_id = min(ids, key=lambda i: load[i])
        log(s, t, "system", "assign", f"Assigned to {s.get(User, t.agent_id).name}")

def record(s, t):
    s.merge(Department(name=t.department))
    s.add(Assignment(ticket_id=t.id, agent_id=t.agent_id, department=t.department))

def set_due(t, s):
    a, b = setting(s, "sla")[t.priority]
    t.response_due, t.resolution_due = t.created_at + timedelta(hours=a), t.created_at + timedelta(hours=b)

def run_ai(t, s):
    text = f"{t.subject}\n{t.description}"
    result = ai.analyze(text)  # no write transaction is open here
    if result:
        t.analysis, t.category, t.priority = result, result["category"], result["urgency"]
        if t.category == "Payment" and t.priority == "Low": t.priority = "Medium"
        t.department = setting(s, "routing").get(t.category, "General Support")
        set_due(t, s)
        s.add(AIAnalysis(ticket_id=t.id, data=result))
        log(s, t, "system", "analysis", f"{result['category']}, {result['sentiment']}, {result['urgency']}: {result['reason']}")
    s.add(Event(ticket_id=t.id, actor="system", kind="ai", text=f"Routed to {t.department}, {t.priority}" if result else "AI unavailable, triage manually"))
    auto_assign(s, t)
    record(s, t)
    s.commit()

@app.post("/my/tickets")
def create(d: NewTicket, u=Depends(me), s=Depends(db)):
    if role(u, s) != "customer": raise HTTPException(403, "Log in as a customer to send tickets")
    t = Ticket(ref="TKT-" + secrets.token_hex(6).upper(), email=u.email, created_at=now(), priority="Medium", **d.model_dump())
    set_due(t, s); s.add(t); s.flush()
    s.add(Owner(ticket_id=t.id, user_id=u.id)); s.commit()
    run_ai(t, s)
    return {"ref": t.ref}

@app.get("/my/tickets")
def mine(u=Depends(me), s=Depends(db)):
    q = select(Ticket).join(Owner, Owner.ticket_id == Ticket.id).where(Owner.user_id == u.id).order_by(Ticket.id.desc())
    return [{"ref": t.ref, "subject": t.subject, "status": t.status, "messages": thread(t, s)} for t in s.scalars(q)]

def thread(t, s):
    q = select(Event).where(Event.ticket_id == t.id, Event.kind.in_(["reply", "customer"])).order_by(Event.id)
    return [{"mine": e.kind == "customer", "text": e.text} for e in s.scalars(q)]

@app.post("/my/tickets/{ref}/messages")
def follow_up(ref: str, d: Reply, u=Depends(me), s=Depends(db)):
    t = s.scalar(select(Ticket).join(Owner, Owner.ticket_id == Ticket.id).where(Ticket.ref == ref, Owner.user_id == u.id))
    if not t: raise HTTPException(404, "Ticket not found")
    if t.status == "Closed": raise HTTPException(409, "This ticket is closed. Please send a new one.")
    log(s, t, f"{u.name} (customer)", "customer", d.message)
    new = {"Waiting for Customer": "In Progress", "Resolved": "Open"}.get(t.status)
    if new:
        log(s, t, "system", "change", f"status: {t.status} → {new}")
        t.status, t.resolved_at = new, None
    s.commit()
    return {"status": t.status}

def get(i, s):
    t = s.get(Ticket, i)
    if not t: raise HTTPException(404, "Ticket not found")
    return t

@app.get("/tickets")
def tickets(q: str = "", status: str = "", u=Depends(staff), s=Depends(db)):
    stmt = select(Ticket).order_by(Ticket.escalated.desc(), Ticket.resolution_due)
    if q: stmt = stmt.where(Ticket.subject.icontains(q) | Ticket.ref.icontains(q))
    if status: stmt = stmt.where(Ticket.status == status)
    return [row(t) for t in s.scalars(stmt)]

@app.get("/agents")
def agents(u=Depends(staff), s=Depends(db)):
    return [{"id": a.id, "name": a.name} for a in s.scalars(select(User).where(User.id.in_(STAFF)))]

@app.get("/tickets/{i}/activity")
def activity(i: int, u=Depends(staff), s=Depends(db)):
    return [row(e) for e in s.scalars(select(Event).where(Event.ticket_id == i).order_by(Event.id))]

@app.patch("/tickets/{i}")
def update(i: int, d: Patch, u=Depends(staff), s=Depends(db)):
    t = get(i, s)
    for k, v in d.model_dump(exclude_unset=True).items():
        if v is None and k != "agent_id": continue
        if k == "agent_id" and v is not None and v not in s.scalars(STAFF).all(): raise HTTPException(422, "Unknown agent")
        old = getattr(t, k)
        if old == v: continue
        setattr(t, k, v)
        s.add(Event(ticket_id=i, actor=u.name, kind="change", text=f"{k}: {old} → {v}"))
        if k == "category":
            old_d, t.department = t.department, setting(s, "routing").get(v, "General Support")
            log(s, t, u.name, "change", f"department: {old_d} → {t.department}")
        if k == "priority": set_due(t, s)
        if k == "status": t.resolved_at = (t.resolved_at or now()) if v in CLOSED else None
    if {"agent_id", "category"} & d.model_fields_set: record(s, t)
    s.commit()
    return row(t)

@app.post("/tickets/{i}/analyze")
def reanalyze(i: int, u=Depends(staff), s=Depends(db)):
    t = get(i, s); run_ai(t, s); return row(t)

@app.post("/tickets/{i}/draft-response")
def make_draft(i: int, u=Depends(staff), s=Depends(db)):
    t = get(i, s)
    try: t.draft = ai.draft("\n".join([t.subject, t.description] + [("Customer: " if x["mine"] else "Support: ") + x["text"] for x in thread(t, s)]))
    except Exception: raise HTTPException(503, "AI unavailable. Write the reply yourself.")
    s.commit()
    return row(t)

@app.post("/tickets/{i}/responses")
def reply(i: int, d: Reply, u=Depends(staff), s=Depends(db)):
    t = get(i, s)
    t.responded_at, t.draft = t.responded_at or now(), ""
    s.add(Event(ticket_id=i, actor=u.name, kind="reply", text=d.message))
    s.add(Response(ticket_id=i, sender_id=u.id, message=d.message))
    s.commit()
    return row(t)

@app.get("/analytics/overview")
def stats(u=Depends(staff), s=Depends(db)):
    ts = list(s.scalars(select(Ticket)))
    names = {a.id: a.name for a in s.scalars(select(User))}
    done = [t for t in ts if t.resolved_at]
    ok = sum(t.resolved_at <= t.resolution_due for t in done)
    chart = lambda c: [{"name": k, "count": v} for k, v in Counter(c).most_common()]
    return {
        "total": len(ts), "open": sum(t.status not in CLOSED for t in ts),
        "sla": round(100 * ok / len(done)) if done else None,
        "hours": round(sum((t.resolved_at - t.created_at).total_seconds() for t in done) / 3600 / len(done), 1) if done else None,
        "Common issues": chart(t.analysis["issue"].lower() for t in ts if t.analysis and t.analysis.get("issue"))[:8],
        "Resolved by agent": chart(names.get(t.agent_id, "Unassigned") for t in done),
        "SLA met by agent": chart(names.get(t.agent_id, "Unassigned") for t in done if t.resolved_at <= t.resolution_due),
        "Department": chart(t.department for t in ts), "Category": chart(t.category for t in ts), "Priority": chart(t.priority for t in ts),
        "Sentiment": chart(t.analysis["sentiment"] for t in ts if t.analysis),
        "Workload": chart(names.get(t.agent_id, "Unassigned") for t in ts if t.status not in CLOSED),
    }

class Assign(BaseModel):
    agent_id: int

@app.post("/tickets/{i}/assign")
def assign(i: int, d: Assign, u=Depends(staff), s=Depends(db)):
    return update(i, Patch(agent_id=d.agent_id), u, s)

@app.put("/tickets/{i}/draft")
def save_draft(i: int, d: Reply, u=Depends(staff), s=Depends(db)):
    t = get(i, s); t.draft = d.message; log(s, t, u.name, "draft", "Draft saved"); s.commit()
    return row(t)

@app.delete("/tickets/{i}/draft")
def reject_draft(i: int, u=Depends(staff), s=Depends(db)):
    t = get(i, s); log(s, t, u.name, "draft", "Draft rejected: " + t.draft); t.draft = ""; s.commit()
    return row(t)

@app.get("/sla/monitor")
def monitor(u=Depends(staff), s=Depends(db)):
    open_ = s.scalars(select(Ticket).where(Ticket.status.not_in(CLOSED)).order_by(Ticket.resolution_due))
    return [{"ref": t.ref, "breached": t.escalated, "minutes_left": int((t.resolution_due - now()).total_seconds() // 60)} for t in open_]

class Policies(BaseModel):
    sla: dict[Literal["Low", "Medium", "High", "Critical"], tuple[int, int]]
class Routing(BaseModel):
    routing: dict[Literal["Payment", "Technical", "Delivery", "Account", "Other"], str]

def save(s, key, value):
    s.merge(Setting(key=key, value=value)); s.commit()
    return setting(s, key)

@app.get("/admin/settings")
def read_settings(u=Depends(admin), s=Depends(db)):
    return {"sla": setting(s, "sla"), "routing": {"Other": "General Support", **setting(s, "routing")}}

@app.post("/admin/sla-policies")
def set_sla(d: Policies, u=Depends(admin), s=Depends(db)):
    if any(h < 1 or h > 720 for pair in d.sla.values() for h in pair): raise HTTPException(422, "Hours must be 1 to 720")
    return save(s, "sla", d.sla)

@app.post("/admin/routing-rules")
def set_routing(d: Routing, u=Depends(admin), s=Depends(db)):
    return save(s, "routing", d.routing)
