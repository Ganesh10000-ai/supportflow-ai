<div align="center">

# 🎫 SupportFlow AI

### AI-powered customer support triage and resolution platform

*AI suggests. Business rules decide. Humans approve.*

![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-SQLAlchemy-003B57?logo=sqlite&logoColor=white)
![Groq](https://img.shields.io/badge/AI-Groq-F55036)

</div>

---

## 📖 Overview

SupportFlow AI takes a customer's message, works out what it is about and how urgent it is, routes it to a department, tracks its deadline and helps the support team reply.

If the AI is unavailable, tickets are still created and the team can handle them manually.

## ✨ Features

| Feature | What it does |
|---|---|
| 📝 **Ticket portal** | Customers submit and track tickets without an account |
| 🤖 **AI triage** | Category, sentiment, urgency, key details, confidence and reason |
| 🧭 **Smart routing** | Python rules assign the department and final priority |
| ✍️ **Reply assistant** | AI drafts, a person edits and approves |
| ⏱️ **SLA monitoring** | Overdue tickets are flagged and escalated every minute |
| 📊 **Analytics** | Category, priority, sentiment, workload, SLA compliance |
| 🔐 **Team login** | JWT and hashed passwords, signup protected by a code |
| 🧾 **Activity log** | Records changes, replies, AI results and escalations |

## 🏗️ Architecture

```mermaid
flowchart LR
    C[Customer] --> UI[React app]
    T[Support team] --> UI
    UI -->|REST| API[FastAPI]
    API --> AI[Groq model]
    API --> R[Business rules]
    API --> DB[(SQLite)]
```

## 🔄 Ticket journey

1. The customer submits a ticket and gets a unique ID.
2. The ticket is saved **before** the AI is called.
3. The AI returns structured data, which Pydantic validates.
4. Rules set the priority, department and deadlines.
5. An agent is assigned, drafts a reply and approves it.
6. The customer checks the status and reply using the ticket ID.

## ⏰ SLA policy

| Priority | First response | Resolution |
|---|---|---|
| 🔴 Critical | 1 hour | 4 hours |
| 🟠 High | 4 hours | 24 hours |
| 🔵 Medium | 8 hours | 48 hours |
| ⚪ Low | 24 hours | 72 hours |

Payment issues are never lower than Medium priority.

## 📁 Project structure

```
supportflow-ai/
├── backend/
│   ├── main.py            # API, rules, SLA monitor
│   ├── ai.py              # AI calls and validation
│   ├── db.py              # Database models
│   └── requirements.txt
├── frontend/
│   ├── src/main.jsx       # Customer and team screens
│   ├── src/style.css
│   └── package.json
└── README.md
```

## 🚀 Run locally

**Backend** (Windows PowerShell):

```powershell
cd backend
pip install -r requirements.txt
$env:GROQ_API_KEY="your-key"
$env:JWT_SECRET="a-long-random-text-of-32-or-more-characters"
$env:SIGNUP_CODE="your-code"
python -m uvicorn main:app --reload
```

**Frontend** (second terminal):

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

## ⚙️ Environment variables

| Variable | Where | Required | Purpose |
|---|---|---|---|
| `GROQ_API_KEY` | Backend | For AI features | Groq access |
| `JWT_SECRET` | Backend | Yes | Signs login tokens |
| `SIGNUP_CODE` | Backend | Yes | Controls team signup |
| `FRONTEND_URL` | Backend | In production | Allowed website (no trailing `/`) |
| `GROQ_MODEL` | Backend | No | Defaults to `openai/gpt-oss-120b` |
| `DATABASE_URL` | Backend | No | Database location |
| `VITE_API_URL` | Frontend | In production | Backend URL |

## ☁️ Deployment

**Render (backend)**
- Root directory: `backend`
- Build: `pip install -r requirements.txt`
- Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`

**Vercel (frontend)**
- Root directory: `frontend`
- Framework: Vite
- Set `VITE_API_URL` to the Render URL

Then set `FRONTEND_URL` on Render to the Vercel URL and redeploy.

> ⚠️ Render's free service loses the SQLite file on restart or redeploy. Use a persistent disk on a paid instance to keep data.

## 🔌 API

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/auth/register`, `/auth/login` | Team access |
| POST | `/public/tickets` | Create a ticket |
| GET | `/public/tickets/{ref}` | Track a ticket |
| GET | `/tickets` | Search and filter |
| PATCH | `/tickets/{id}` | Update or assign |
| POST | `/tickets/{id}/analyze` | Re-run AI |
| POST | `/tickets/{id}/draft-response` | Draft a reply |
| POST | `/tickets/{id}/responses` | Publish a reply |
| GET | `/tickets/{id}/activity` | Ticket history |
| GET | `/agents` | List team members |
| GET | `/analytics/overview` | Dashboard data |

Interactive docs are available at `/docs` on the backend.

## 🗺️ Roadmap

- [ ] Automated tests
- [ ] Email notifications
- [ ] Editable SLA rules
- [ ] Customer follow-up messages
- [ ] Rate limiting on the public form
- [ ] Role-based access

## 👨‍💻 Author

**Ganesh** · [@Ganesh10000-ai](https://github.com/Ganesh10000-ai)

<div align="center">

⭐ If you find this project useful, give it a star!

</div>
