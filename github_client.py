import json
import os
import re
import urllib.error
import urllib.request

GITHUB_API = "https://api.github.com"
REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def _validate_target(repo: str, pr_number: int) -> None:
    if not REPO_PATTERN.match(repo):
        raise ValueError(f"Invalid repo format '{repo}'. Expected 'owner/repo'.")
    if pr_number < 1:
        raise ValueError(f"Invalid PR number '{pr_number}'. Must be >= 1.")


def _headers(accept: str, token: str | None) -> dict[str, str]:
    headers = {
        "Accept": accept,
        "User-Agent": "langgraph-pr-reviewer",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def fetch_pr_diff(repo: str, pr_number: int, token: str | None = None) -> str:
    """Fetch the raw unified diff for a GitHub Pull Request."""
    _validate_target(repo, pr_number)
    token = token if token is not None else os.environ.get("GITHUB_TOKEN")
    url = f"{GITHUB_API}/repos/{repo}/pulls/{pr_number}"
    req = urllib.request.Request(
        url,
        headers=_headers("application/vnd.github.v3.diff", token),
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"GitHub API failed to fetch PR diff ({exc.code} {exc.reason}): {detail[:300]}"
        ) from exc


def post_pr_comment(
    repo: str, pr_number: int, body: str, token: str | None = None
) -> dict:
    """Post a general review comment on a GitHub Pull Request."""
    _validate_target(repo, pr_number)
    token = token if token is not None else os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError(
            "GITHUB_TOKEN is not set. Add a fine-grained token with 'Pull requests: Read and write' to .env."
        )
    url = f"{GITHUB_API}/repos/{repo}/issues/{pr_number}/comments"
    payload = json.dumps({"body": body}).encode("utf-8")
    headers = _headers("application/vnd.github+json", token)
    headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"GitHub API failed to post PR comment ({exc.code} {exc.reason}): {detail[:300]}"
        ) from exc