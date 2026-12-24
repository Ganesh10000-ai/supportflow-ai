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

function MyTicket({ t, reload }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  return <div className="mine">
    <div className="row"><span style={{ flex: 1 }}><b>{t.subject}</b><br />{t.ref}</span>
      <button aria-expanded={open} onClick={() => { setOpen(!open); if (!open) reload(); }}>{open ? "Hide status" : "View status"}</button></div>
    {open && <><p>Status: <b>{t.status}</b></p>
      {t.messages.length ? t.messages.map((x, i) => <p className={x.mine ? "msg you" : "msg"} key={i}><b>{x.mine ? "You" : "Support team"}</b><br />{x.text}</p>) : <p className="hint">No replies yet.</p>}
      {t.status === "Closed" ? <p className="hint">This ticket is closed. Send a new one if you still need help.</p> :
        <form onSubmit={(e) => { e.preventDefault(); run(api(`/my/tickets/${t.ref}/messages`, { message: text }).then(() => { setText(""); reload(); })); }}>
          <textarea rows="3" aria-label="Your reply" placeholder="Write a reply…" required value={text} onChange={(e) => setText(e.target.value)} />
          <button>Send reply</button></form>}</>}
  </div>;
}

function Customer() {
  const [list, setList] = useState([]);
  const [busy, setBusy] = useState(false);
  const load = () => run(api("/my/tickets").then(setList));
  useEffect(() => { load(); }, []);
  return <><header className="hero"><h2>Need help? Send us your problem</h2><p>Fill in the form, then follow status and replies under “My tickets”.</p></header>
    <div className="two"><section className="card"><h3>New ticket</h3>
      <form onSubmit={(e) => { const v = values(e), form = e.target; setBusy(true);
        run(api("/my/tickets", v).then(() => { form.reset(); load(); })).finally(() => setBusy(false)); }}>
        <Field name="subject" label="Subject" /><textarea name="description" rows="5" placeholder="What happened?" required minLength="10" />
        <button disabled={busy}>{busy ? "Sending…" : "Send ticket"}</button></form></section>
    <section className="card"><h3>My tickets</h3><button onClick={load}>Refresh</button>
      {list.length ? list.map((t) => <MyTicket key={t.ref} t={t} reload={load} />) : <p className="hint">Tickets you send will appear here.</p>}</section></div></>;
}

function Auth({ done }) {
  const [isNew, setNew] = useState(false);
  return <form onSubmit={(e) => run(api(isNew ? "/auth/register" : "/auth/login", values(e)).then((r) => { localStorage.token = r.token; localStorage.role = r.role; done(r.role); }))}>
    <h2>{isNew ? "Create account" : "Log in"}</h2>
    <p className="hint">Customers send and track tickets. Support staff manage them.</p>
    {isNew && <><Field name="name" label="Name" /><input name="code" placeholder="Staff signup code (customers leave empty)" aria-label="Staff signup code" /></>}
    <Field name="email" type="email" label="Email" /><Field name="password" type="password" label="Password" />
    <button>{isNew ? "Create account" : "Log in"}</button>
    <a href="#" onClick={(e) => { e.preventDefault(); setNew(!isNew); }}>{isNew ? "I have an account" : "New here? Create an account"}</a>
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
        <button disabled={!text} onClick={() => act("/draft", { message: text }, "PUT")}>Save draft</button>
        <button onClick={() => { act("/draft", undefined, "DELETE"); setText(""); }}>Reject draft</button></div>
      {log.map((e) => <p key={e.id}><small>{e.actor}: {e.text}</small></p>)}
    </>}
  </div>;
}

function Settings() {
  const [c, setC] = useState();
  useEffect(() => { run(api("/admin/settings").then(setC)); }, []);
  if (!c) return <p>Loading…</p>;
  const save = (path, key) => run(api(path, { [key]: c[key] }).then(() => alert("Saved")));
  return <div className="two">
    <section className="card"><h3>SLA targets</h3><div className="sla head"><span>Priority</span><span>First response (h)</span><span>Resolution (h)</span></div>{["Critical", "High", "Medium", "Low"].map((p) => [p, c.sla[p]]).map(([p, v]) => <div className="sla" key={p}><b>{p}</b>{[0, 1].map((n) => <input key={n} type="number" min="1" aria-label={p + (n ? " resolution" : " response")} value={v[n]} onChange={(e) => setC({ ...c, sla: { ...c.sla, [p]: v.map((x, i) => i === n ? Number(e.target.value) : x) } })} />)}</div>)}
      <button onClick={() => save("/admin/sla-policies", "sla")}>Save SLA</button></section>
    <section className="card"><h3>Routing rules</h3>{Object.entries(c.routing).map(([k, v]) => <label key={k}>{k}<input value={v} onChange={(e) => setC({ ...c, routing: { ...c.routing, [k]: e.target.value } })} /></label>)}
      <button onClick={() => save("/admin/routing-rules", "routing")}>Save routing</button></section>
  </div>;
}

function Team() {
  const [list, setList] = useState([]), [agents, setAgents] = useState([]), [stats, setStats] = useState();
  const [tab, setTab] = useState("Dashboard");
  const [q, setQ] = useState(""), [status, setStatus] = useState("");
  const [sort, setSort] = useState("Due first");
  const rank = ["Critical", "High", "Medium", "Low"];
  const sorters = { "Due first": () => 0, Newest: (a, b) => b.id - a.id, Oldest: (a, b) => a.id - b.id, Priority: (a, b) => rank.indexOf(a.priority) - rank.indexOf(b.priority) };
  const load = () => run(Promise.all([api(`/tickets?q=${encodeURIComponent(q)}&status=${status}`), api("/agents"), api("/analytics/overview")])
    .then(([a, b, c]) => { setList(a); setAgents(b); setStats(c); }));
  useEffect(() => { load(); }, [q, status]);
  return <>
    <div className="tabs">{["Dashboard", "Tickets", ...(localStorage.role === "admin" ? ["Settings"] : [])].map((x) => <button key={x} aria-pressed={tab === x} onClick={() => { setTab(x); load(); }}>{x}</button>)}</div>
    <p className="hint">{{ Dashboard: "An overview of all tickets. Charts fill in as customers send tickets.", Tickets: "Press Open on a ticket to read it, assign it, draft a reply with AI and publish it. Change its status to Resolved when done.", Settings: "Set how quickly each priority must be answered and solved, and which department handles each category." }[tab]}</p>
    {tab === "Settings" ? <Settings /> : tab === "Dashboard" ? (stats ? <>
      <div className="kpis">{[["Total tickets", stats.total], ["Open now", stats.open], ["SLA met", stats.sla == null ? "n/a" : stats.sla + "%"], ["Avg. resolution", stats.hours == null ? "n/a" : stats.hours + " h"]].map(([k, v]) => <div className="card" key={k}><strong>{v}</strong>{k}</div>)}</div>
      <div className="charts">{["Category", "Priority", "Sentiment", "Department", "Workload", "Common issues", "Resolved by agent", "SLA met by agent"].map((k) => <div key={k} className="card"><h3>{k}</h3>
        {!stats[k].length ? <p className="hint">{{ Category: "What tickets are about.", Priority: "How urgent tickets are.", Sentiment: "How customers feel.", Department: "Which team handles tickets.", Workload: "Open tickets per team member.", "Common issues": "Problems reported most often.", "Resolved by agent": "Tickets each member has resolved.", "SLA met by agent": "Tickets each member resolved on time." }[k]} No data yet.</p> : <ResponsiveContainer height={200}><BarChart data={stats[k]}><XAxis dataKey="name" tick={{ fontSize: 12 }} /><YAxis allowDecimals={false} width={28} /><Tooltip /><Bar dataKey="count" fill="#2563eb" radius={[4, 4, 0, 0]} maxBarSize={48} /></BarChart></ResponsiveContainer>}</div>)}</div></> : <p>Loading…</p>) : <>
    <div className="row"><input placeholder="Search subject or ID" value={q} onChange={(e) => setQ(e.target.value)} />
      <select aria-label="Status filter" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option>{["Open", "In Progress", "Waiting for Customer", "Resolved", "Closed"].map((x) => <option key={x}>{x}</option>)}</select>
      <select aria-label="Sort" value={sort} onChange={(e) => setSort(e.target.value)}>{Object.keys(sorters).map((x) => <option key={x}>{x}</option>)}</select>
      <button onClick={load}>Refresh</button></div>
    {list.length ? [...list].sort(sorters[sort]).map((t) => <Ticket key={t.id} t={t} agents={agents} reload={load} />) : <p className="hint">No tickets to show. Customers send them after logging in, or clear your search and filter.</p>}
    </>}
  </>;
}

function App() {
  const [role, setRole] = useState(localStorage.token ? localStorage.role : "");
  return <><nav><h1>SupportFlow AI</h1>{role && <><span>{{ customer: "Customer", agent: "Team workspace (agent)", admin: "Team workspace (admin)" }[role]}</span>
    <button onClick={() => { localStorage.clear(); setRole(""); }}>Log out</button></>}</nav>
    {!role ? <Auth done={setRole} /> : role === "customer" ? <Customer /> : <Team />}</>;
}
createRoot(document.getElementById("root")).render(<App />);
