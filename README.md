# PR Review Bot

An AI-powered GitHub pull request reviewer built with FastAPI and Claude. Paste any PR URL and get a structured code review streamed back in real time.

## Features

- Fetches PR diffs directly from the GitHub API
- Streams AI review token-by-token using Server-Sent Events
- Covers bugs, security issues, code quality, and actionable suggestions
- Clean terminal-themed UI built with Next.js and Tailwind

## Tech Stack

**Backend** — Python, FastAPI, Anthropic Claude API, hosted on Railway  
**Frontend** — Next.js, TypeScript, Tailwind CSS, hosted on Vercel

## Getting Started

### Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # add your GITHUB_TOKEN and ANTHROPIC_API_KEY
uvicorn main:app --reload
```

### Frontend

```bash
cd frontend
npm install
cp .env.example .env.local  # set NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev
```

## Environment Variables

| Variable              | Where    | Description                         |
| --------------------- | -------- | ----------------------------------- |
| `GITHUB_TOKEN`        | Backend  | GitHub PAT with `public_repo` scope |
| `ANTHROPIC_API_KEY`   | Backend  | From console.anthropic.com          |
| `NEXT_PUBLIC_API_URL` | Frontend | URL of the running backend          |

## Deployment

Backend → [Railway](https://railway.app) · Frontend → [Vercel](https://vercel.com)  
Set environment variables in each platform's dashboard.
