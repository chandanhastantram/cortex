"""
Cortex Web Fetch Tool
---
Lightweight tool giving the agent the ability to fetch and read any URL.
"""
from __future__ import annotations

import re


async def web_fetch(url: str, max_chars: int = 3000) -> str:
    """
    Fetch the text content of a URL.

    Args:
        url: Full URL to fetch (http/https)
        max_chars: Max characters to return (default 3000)
    """
    try:
        import httpx
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (compatible; CortexBot/0.1; +https://github.com/cortex)"
            )
        }
        async with httpx.AsyncClient(follow_redirects=True, timeout=15.0) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "")
            raw = resp.text

        # Strip HTML tags for readability
        if "html" in content_type.lower():
            raw = re.sub(r"<style[^>]*>.*?</style>", " ", raw, flags=re.DOTALL | re.IGNORECASE)
            raw = re.sub(r"<script[^>]*>.*?</script>", " ", raw, flags=re.DOTALL | re.IGNORECASE)
            raw = re.sub(r"<[^>]+>", " ", raw)
            raw = re.sub(r"[ \t]{2,}", " ", raw)
            raw = re.sub(r"\n{3,}", "\n\n", raw)
            raw = raw.strip()

        if len(raw) > max_chars:
            raw = raw[:max_chars] + f"\n... [truncated — {len(raw)} chars total]"

        return f"[URL: {url}]\n{raw}"

    except Exception as e:
        return f"[ERROR] Failed to fetch {url}: {e}"


def get_web_tools() -> list:
    """Return web tools for registration with the agent."""
    from cortex.agent.tools import Tool

    return [
        Tool(
            name="web_fetch",
            description=(
                "Fetch and read the text content of any URL. Use this to get information "
                "from websites, documentation, APIs, or any public web page."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "Full URL to fetch (must start with http:// or https://)",
                    },
                    "max_chars": {
                        "type": "integer",
                        "description": "Maximum characters to return (default 3000, max 8000)",
                    },
                },
                "required": ["url"],
            },
            func=web_fetch,
        )
    ]
