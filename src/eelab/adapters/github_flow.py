"""GitHub Publish (POST /user/repos) vs Push flow helpers."""

from __future__ import annotations

import json
import urllib.request
from typing import Literal


def choose_github_action(has_remote: bool) -> Literal["publish", "push"]:
    """Return 'publish' when no git remote is configured, otherwise 'push'."""
    return "push" if has_remote else "publish"


def build_publish_payload(name: str, private: bool = True) -> dict[str, object]:
    """Build JSON payload for GitHub POST /user/repos."""
    if not name.strip():
        raise ValueError("Repository name must not be empty")
    return {"name": name.strip(), "private": private}


def create_github_repo_api(token: str, name: str, private: bool = True) -> dict[str, object]:
    """Create a GitHub repository via HTTPS API using caller-supplied token."""
    body = json.dumps(build_publish_payload(name, private=private)).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/user/repos",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "eelab-cli",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        decoded = json.loads(resp.read().decode("utf-8"))
        if not isinstance(decoded, dict):
            raise RuntimeError("Unexpected GitHub API response")
        return decoded
