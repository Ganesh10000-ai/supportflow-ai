import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";
import "./style.css";

const API = import.meta.env.VITE_API_URL || "http://localhost:8000";
async function api(path, body, method = body ? "POST" : "GET") {
  const r = await fetch(API + path, { method, body: body && JSON.stringify(body),
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + localStorage.token } });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && !path.startsWith("/auth")) { localStorage.clear(); location.reload(); }
  if (!r.ok) throw Error(typeof data.detail === "string" ? data.detail : "Check the fields (password needs 8+ characters)");
  return data;
}
const run = (p) => p.catch((e) => alert(e.message));
const values = (e) => { e.preventDefault(); return Object.fromEntries(new FormData(e.target)); };
const Field = (p) => <input name={p.name} placeholder={p.label} aria-label={p.label} required {...p} />;

function Customer() {
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  return <>
    <header className="hero"><h2>How can we help?</h2><p>Tell us what happened and keep your ticket ID to follow progress.</p></header>
    <div className="two"><section className="card"><h3>New ticket</h3>
    <form onSubmit={(e) => { const v = values(e); setBusy(true);
      run(api("/public/tickets", v).then((t) => setMsg("Ticket created. Save this ID: " + t.ref))).finally(() => setBusy(false)); }}>
      <Field name="email" type="email" label="Your email" /><Field name="subject" label="Subject" />
      <textarea name="description" rows="5" placeholder="What happened?" required minLength="10" />
      <button disabled={busy}>{busy ? "Sending…" : "Send ticket"}</button>
    </form>
    </section><section className="card"><h3>Track a ticket</h3>
    <form onSubmit={(e) => { const { ref } = values(e);
      run(api("/public/tickets/" + encodeURIComponent(ref.trim())).then((t) => setMsg([t.status, ...t.replies].join("\n\n")))); }}>
      <Field name="ref" label="Ticket ID" /><button>Check status</button>
    </form>
    <p role="status">{msg}</p></section></div>
  </>;
}

function Auth({ done }) {
  const [isNew, setNew] = useState(false);
  return <form onSubmit={(e) => run(api(isNew ? "/auth/register" : "/auth/login", values(e)).then((r) => { localStorage.token = r.token; done(); }))}>
    <h2>Team {isNew ? "signup" : "login"}</h2>
    {isNew && <><Field name="name" label="Name" /><Field name="code" label="Signup code" /></>}
    <Field name="email" type="email" label="Email" /><Field name="password" type="password" label="Password" />
    <button>{isNew ? "Create account" : "Log in"}</button>
    <a href="#team" onClick={() => setNew(!isNew)}>{isNew ? "I have an account" : "Create an account"}</a>
  </form>;
}

function Ticket({ t, agents, reload }) {
  const [log, setLog] = useState([]);
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const load = () => run(api(`/tickets/${t.id}/activity`).then(setLog));
  const act = (path, body, method = "POST") => run(api(`/tickets/${t.id}${path}`, body, method).then((r) => { if (path === "/draft-response") setText(r.draft); load(); reload(); }));
  const pick = (key, list) => <select aria-label={key} value={t[key]} onChange={(e) => act("", { [key]: e.target.value }, "PATCH")}>{list.map((x) => <option key={x}>{x}</option>)}</select>;
  return <div className={"ticket " + t.priority}>
    <div className="row"><b>{t.subject}</b><span>{t.ref}, {t.department}, due {new Date(t.resolution_due + "Z").toLocaleString()} {t.escalated ? <em className="bad">Escalated</em> : !t.resolved_at && new Date(t.resolution_due + "Z") - Date.now() < 4 * 36e5 && <em className="soon">Due soon</em>}</span>
      <button onClick={() => { setOpen(!open); setText(t.draft); load(); }}>{open ? "Close" : "Open"}</button></div>
    {open && <>
      <p>{t.description}</p>
      <p>{t.analysis ? `AI: ${t.analysis.sentiment}, ${Math.round(t.analysis.confidence * 100)}% confident. ${t.analysis.reason} ${JSON.stringify(t.analysis.entities)}` : "No AI analysis yet."}</p>
      <div className="row">
        {pick("status", ["Open", "In Progress", "Waiting for Customer", "Resolved", "Closed"])}
        {pick("priority", ["Low", "Medium", "High", "Critical"])}
        {pick("category", ["Payment", "Technical", "Delivery", "Account", "Other"])}
        <select aria-label="Agent" value={t.agent_id ?? ""} onChange={(e) => act("", { agent_id: e.target.value ? Number(e.target.value) : null }, "PATCH")}>
          <option value="">Unassigned</option>{agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
        <button onClick={() => act("/analyze")}>Re-run AI</button>
      </div>
      <textarea rows="5" aria-label="Reply" value={text} onChange={(e) => setText(e.target.value)} />
      <div className="row"><button onClick={() => act("/draft-response")}>Draft with AI</button>
        <button disabled={!text} onClick={() => { act("/responses", { message: text }); setText(""); }}>Approve and publish</button>
        <button onClick={() => setText("")}>Discard</button></div>
      {log.map((e) => <p key={e.id}><small>{e.actor}: {e.text}</small></p>)}
    </>}
  </div>;
}

function Team() {
  const [list, setList] = useState([]), [agents, setAgents] = useState([]), [stats, setStats] = useState();
  const [tab, setTab] = useState("Dashboard");
  const [q, setQ] = useState(""), [status, setStatus] = useState("");
  const load = () => run(Promise.all([api(`/tickets?q=${encodeURIComponent(q)}&status=${status}`), api("/agents"), api("/analytics/overview")])
    .then(([a, b, c]) => { setList(a); setAgents(b); setStats(c); }));
  useEffect(() => { load(); }, [q, status]);
  return <>
    <div className="tabs">{["Dashboard", "Tickets"].map((x) => <button key={x} aria-pressed={tab === x} onClick={() => { setTab(x); load(); }}>{x}</button>)}</div>
    {tab === "Dashboard" ? (stats ? <>
      <div className="kpis">{[["Total tickets", stats.total], ["Open now", stats.open], ["SLA met", stats.sla == null ? "n/a" : stats.sla + "%"], ["Avg. resolution", stats.hours == null ? "n/a" : stats.hours + " h"]].map(([k, v]) => <div className="card" key={k}><strong>{v}</strong>{k}</div>)}</div>
      <div className="charts">{["Category", "Priority", "Sentiment", "Department", "Workload"].map((k) => <div key={k} className="card"><h3>{k}</h3>
        <ResponsiveContainer height={200}><BarChart data={stats[k]}><XAxis dataKey="name" tick={{ fontSize: 12 }} /><YAxis allowDecimals={false} width={28} /><Tooltip /><Bar dataKey="count" fill="#4f46e5" radius={[6, 6, 0, 0]} /></BarChart></ResponsiveContainer></div>)}</div></> : <p>Loading…</p>) : <>
    <div className="row"><input placeholder="Search subject or ID" value={q} onChange={(e) => setQ(e.target.value)} />
      <select aria-label="Status filter" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option>{["Open", "In Progress", "Waiting for Customer", "Resolved", "Closed"].map((x) => <option key={x}>{x}</option>)}</select>
      <button onClick={load}>Refresh</button></div>
    {list.length ? list.map((t) => <Ticket key={t.id} t={t} agents={agents} reload={load} />) : <p>No tickets to show.</p>}
    </>}
  </>;
}

function App() {
  const [page, setPage] = useState(location.hash);
  const [authed, setAuthed] = useState(!!localStorage.token);
  useEffect(() => { onhashchange = () => setPage(location.hash); }, []);
  return <><nav><h1>SupportFlow AI</h1><a href="#">Customer</a><a href="#team">Team</a>
    {authed && <button onClick={() => { localStorage.clear(); setAuthed(false); }}>Log out</button>}</nav>
    {page !== "#team" ? <Customer /> : authed ? <Team /> : <Auth done={() => setAuthed(true)} />}</>;
}
createRoot(document.getElementById("root")).render(<App />);
