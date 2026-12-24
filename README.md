# SupportFlow AI

## Run locally
Backend:
    cd backend
    pip install -r requirements.txt
    export JWT_SECRET=$(openssl rand -hex 32) SIGNUP_CODE=choose-a-code GROQ_API_KEY=your-key
    uvicorn main:app --reload
Frontend (second terminal):
    cd frontend && npm install && npm run dev

## Deploy
1. Push this folder to a GitHub repo.
2. Render > New Web Service. Root directory: backend. Build: pip install -r requirements.txt
   Start: uvicorn main:app --host 0.0.0.0 --port $PORT
   Env: JWT_SECRET (long random), SIGNUP_CODE, GROQ_API_KEY, FRONTEND_URL (step 3)
3. Vercel > New Project. Root directory: frontend. Env: VITE_API_URL = your Render URL.
4. Set FRONTEND_URL on Render to the Vercel URL (no trailing slash) and redeploy.

## Data persistence
Render's free service loses the SQLite file on restart or redeploy. To keep data, use a paid instance,
attach a disk at /var/data and set DATABASE_URL=sqlite:////var/data/support.db
