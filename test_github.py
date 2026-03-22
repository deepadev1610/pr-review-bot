"""
Run this to verify your GitHub token and diff fetching work
before starting the full server.

Usage:
  python test_github.py https://github.com/owner/repo/pull/123
"""
import asyncio
import sys
import os
from dotenv import load_dotenv

load_dotenv()

# Inline the functions here so you can test without starting FastAPI
import httpx
import re


async def test_fetch(pr_url: str):
    pattern = r"github\.com/([^/]+)/([^/]+)/pull/(\d+)"
    match = re.search(pattern, pr_url)
    if not match:
        print("❌ Invalid PR URL")
        return

    owner, repo, pr_number = match.group(1), match.group(2), int(match.group(3))
    token = os.getenv("GITHUB_TOKEN")
    if not token or token == "ghp_your_token_here":
        print("❌ Set GITHUB_TOKEN in your .env file first")
        return

    print(f"Fetching PR #{pr_number} from {owner}/{repo}...")

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    async with httpx.AsyncClient() as client:
        # Metadata
        resp = await client.get(
            f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_number}",
            headers=headers
        )
        if resp.status_code != 200:
            print(f"❌ Metadata fetch failed: {resp.status_code} — {resp.text[:200]}")
            return

        meta = resp.json()
        print(f"\n✅ PR found!")
        print(f"   Title:    {meta['title']}")
        print(f"   Author:   {meta['user']['login']}")
        print(f"   Files:    {meta['changed_files']} changed")
        print(f"   Stats:    +{meta['additions']} / -{meta['deletions']}")

        # Diff
        diff_headers = {**headers, "Accept": "application/vnd.github.diff"}
        diff_resp = await client.get(
            f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_number}",
            headers=diff_headers
        )
        if diff_resp.status_code != 200:
            print(f"❌ Diff fetch failed: {diff_resp.status_code}")
            return

        diff = diff_resp.text
        print(f"\n✅ Diff fetched! ({len(diff)} chars)")
        print("\n--- First 500 chars of diff ---")
        print(diff[:500])
        print("--- end ---")
        print("\n🎉 GitHub integration working. Run: uvicorn main:app --reload")


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else ""
    if not url:
        print("Usage: python test_github.py https://github.com/owner/repo/pull/123")
        sys.exit(1)
    asyncio.run(test_fetch(url))
