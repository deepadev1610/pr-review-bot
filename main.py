import os
import re
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from dotenv import load_dotenv
import anthropic
import json

load_dotenv()

app = FastAPI(title="PR Review Bot")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", os.getenv("FRONTEND_URL", "")],
    allow_methods=["*"],
    allow_headers=["*"],
)

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

claude = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


# ── Models ────────────────────────────────────────────────────────────────────

class PRRequest(BaseModel):
    pr_url: str


# ── GitHub helpers ─────────────────────────────────────────────────────────────

def parse_pr_url(url: str) -> tuple[str, str, int]:
    """
    Parse a GitHub PR URL into (owner, repo, pr_number).
    Supports:
      https://github.com/owner/repo/pull/123
      https://github.com/owner/repo/pull/123/files
    """
    pattern = r"github\.com/([^/]+)/([^/]+)/pull/(\d+)"
    match = re.search(pattern, url)
    if not match:
        raise HTTPException(
            status_code=400,
            detail="Invalid GitHub PR URL. Expected: https://github.com/owner/repo/pull/123"
        )
    owner, repo, pr_number = match.groups()
    return owner, repo, int(pr_number)


async def fetch_pr_metadata(owner: str, repo: str, pr_number: int) -> dict:
    """Fetch PR title, description, and author from GitHub API."""
    url = f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_number}"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    async with httpx.AsyncClient() as client:
        resp = await client.get(url, headers=headers)

    if resp.status_code == 401:
        raise HTTPException(status_code=401, detail="Invalid GitHub token.")
    if resp.status_code == 404:
        raise HTTPException(status_code=404, detail=f"PR #{pr_number} not found in {owner}/{repo}.")
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=f"GitHub API error: {resp.status_code}")

    data = resp.json()
    return {
        "title": data["title"],
        "description": data.get("body") or "(no description)",
        "author": data["user"]["login"],
        "base_branch": data["base"]["ref"],
        "head_branch": data["head"]["ref"],
        "changed_files": data["changed_files"],
        "additions": data["additions"],
        "deletions": data["deletions"],
    }


async def fetch_pr_diff(owner: str, repo: str, pr_number: int) -> str:
    """
    Fetch the unified diff for a PR using the GitHub diff media type.
    Returns the raw diff string.
    """
    url = f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_number}"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        # This magic Accept header tells GitHub to return a unified diff
        "Accept": "application/vnd.github.diff",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    async with httpx.AsyncClient(follow_redirects=True, timeout=30) as client:
        resp = await client.get(url, headers=headers)

    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=f"Failed to fetch diff: {resp.status_code}")

    diff = resp.text

    # Truncate very large diffs to avoid blowing Claude's context window.
    # 8000 chars ≈ ~2000 tokens — comfortable for Sonnet.
    MAX_DIFF_CHARS = 8000
    if len(diff) > MAX_DIFF_CHARS:
        diff = diff[:MAX_DIFF_CHARS] + "\n\n[... diff truncated — showing first 8000 chars ...]"

    return diff


# ── Review prompt ──────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are an expert code reviewer. Your job is to review GitHub pull request diffs and provide clear, actionable feedback.

Structure your review using these exact sections:

## Summary
2-3 sentences on what this PR does and your overall impression.

## Bugs & Logic Issues
List any bugs, off-by-one errors, null pointer risks, race conditions, or incorrect logic. Be specific with line references when possible.

## Security Concerns
Flag any security issues: injection risks, exposed secrets, improper auth, insecure defaults, etc. Write "None found." if clean.

## Code Quality
Comment on readability, naming, complexity, duplication, and adherence to language idioms. Keep this constructive.

## Suggestions
Up to 3 concrete, prioritised improvements the author should make before merging.

## Verdict
One of: ✅ Approve | ⚠️ Approve with minor changes | 🔄 Request changes | ❌ Needs major rework

---
Rules:
- Be direct and specific — vague feedback wastes the author's time.
- Reference file names and approximate line numbers when you can.
- Do not re-explain the diff back to the author.
- If the diff is too small to review meaningfully, say so briefly.
"""


def build_user_message(meta: dict, diff: str) -> str:
    return f"""Please review this pull request.

**PR:** {meta['title']}
**Author:** {meta['author']}
**Branch:** `{meta['head_branch']}` → `{meta['base_branch']}`
**Stats:** {meta['changed_files']} files changed, +{meta['additions']} / -{meta['deletions']}

**Description:**
{meta['description']}

**Diff:**
```diff
{diff}
```"""


# ── Endpoints ──────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/review")
async def review_pr(request: PRRequest):
    """
    Main endpoint. Accepts a PR URL, fetches the diff from GitHub,
    then streams a Claude code review back as Server-Sent Events (SSE).
    """
    owner, repo, pr_number = parse_pr_url(request.pr_url)

    # Fetch metadata and diff in parallel would be nicer, but sequential is
    # simpler and the latency is fine for a demo.
    meta = await fetch_pr_metadata(owner, repo, pr_number)
    diff = await fetch_pr_diff(owner, repo, pr_number)

    user_message = build_user_message(meta, diff)

    async def stream_review():
        # First, emit the PR metadata so the frontend can render the header
        # before the review text starts streaming in.
        yield f"data: {json.dumps({'type': 'meta', 'data': meta})}\n\n"

        # Stream Claude's review token by token
        with claude.messages.stream(
            model="claude-sonnet-4-20250514",
            max_tokens=1500,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        ) as stream:
            for text in stream.text_stream:
                yield f"data: {json.dumps({'type': 'text', 'data': text})}\n\n"

        yield f"data: {json.dumps({'type': 'done'})}\n\n"

    return StreamingResponse(
        stream_review(),
        media_type="text/event-stream",
        headers={
            # Disable buffering so tokens reach the browser immediately
            "X-Accel-Buffering": "no",
            "Cache-Control": "no-cache",
        },
    )


# Test PR changes - Sample commit message
# This is a test pull request for validating the review bot workflow
