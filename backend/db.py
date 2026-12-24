import os
from datetime import datetime, timezone
from sqlalchemy import create_engine, event, ForeignKey, JSON
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column as col, sessionmaker

url = os.getenv("DATABASE_URL", "sqlite:///./support.db").replace("postgresql://", "postgresql+psycopg://", 1)
lite = url.startswith("sqlite")
engine = create_engine(url, pool_pre_ping=True, connect_args={"check_same_thread": False} if lite else {})
if lite:
    @event.listens_for(engine, "connect")
    def pragmas(c, _):
        c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA journal_mode=WAL")
Session = sessionmaker(engine)
now = lambda: datetime.now(timezone.utc).replace(tzinfo=None)

class Base(DeclarativeBase): pass
class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = col(primary_key=True)
    name: Mapped[str]
    email: Mapped[str] = col(unique=True)
    password_hash: Mapped[str]
class Ticket(Base):
    __tablename__ = "tickets"
    id: Mapped[int] = col(primary_key=True)
    ref: Mapped[str] = col(unique=True)
    email: Mapped[str]
    subject: Mapped[str]
    description: Mapped[str]
    status: Mapped[str] = col(default="Open", index=True)
    category: Mapped[str] = col(default="Other")
    priority: Mapped[str] = col(default="Medium")
    department: Mapped[str] = col(default="General Support")
    agent_id: Mapped[int | None] = col(ForeignKey("users.id"))
    analysis: Mapped[dict | None] = col(JSON)
    draft: Mapped[str] = col(default="")
    escalated: Mapped[bool] = col(default=False)
    created_at: Mapped[datetime] = col(default=now)
    response_due: Mapped[datetime]
    resolution_due: Mapped[datetime]
    responded_at: Mapped[datetime | None]
    resolved_at: Mapped[datetime | None]
class Event(Base):  # replies and audit trail
    __tablename__ = "events"
    id: Mapped[int] = col(primary_key=True)
    ticket_id: Mapped[int] = col(ForeignKey("tickets.id"), index=True)
    actor: Mapped[str]
    kind: Mapped[str]
    text: Mapped[str]
    created_at: Mapped[datetime] = col(default=now)
class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = col(primary_key=True)
    value: Mapped[dict] = col(JSON)
class Department(Base):
    __tablename__ = "departments"
    name: Mapped[str] = col(primary_key=True)
class History:
    id: Mapped[int] = col(primary_key=True)
    ticket_id: Mapped[int] = col(ForeignKey("tickets.id"), index=True)
    created_at: Mapped[datetime] = col(default=now)
class AIAnalysis(History, Base):
    __tablename__ = "ticket_ai_analysis"
    data: Mapped[dict] = col(JSON)
class Assignment(History, Base):
    __tablename__ = "ticket_assignments"
    agent_id: Mapped[int | None] = col(ForeignKey("users.id"))
    department: Mapped[str]
class Response(History, Base):
    __tablename__ = "responses"
    sender_id: Mapped[int] = col(ForeignKey("users.id"))
    message: Mapped[str]
class CustomerAccount(Base):
    __tablename__ = "customer_accounts"
    user_id: Mapped[int] = col(ForeignKey("users.id"), primary_key=True)
class Owner(Base):
    __tablename__ = "ticket_owners"
    ticket_id: Mapped[int] = col(ForeignKey("tickets.id"), primary_key=True)
    user_id: Mapped[int] = col(ForeignKey("users.id"), index=True)
Base.metadata.create_all(engine)
