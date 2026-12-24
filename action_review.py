import os
import sys

from github_client import fetch_pr_diff, post_pr_comment
from graph import _format_github_comment, review_with_llm, scan_static


def main() -> None:
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    pr_raw = os.environ.get("PR_NUMBER", "").strip()

    if not repo or not pr_raw.isdigit():
        print("Error: GITHUB_REPOSITORY and numeric PR_NUMBER must be set.", file=sys.stderr)
        sys.exit(1)

    if not os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY secret is not configured; skipping automated review.")
        return

    pr_number = int(pr_raw)
    print(f"Fetching diff for {repo}#{pr_number} ...")
    diff_text = fetch_pr_diff(repo, pr_number)

    state = {
        "pr_id": f"{repo}#{pr_number}",
        "repo": repo,
        "pr_number": pr_number,
        "diff_text": diff_text,
        "static_flags": [],
        "risk_level": "medium",
        "proposed_comment": "",
        "decision": "approve",
        "final_status": "",
        "comment_url": "",
    }

    state.update(scan_static(state))
    state.update(review_with_llm(state))

    body = (
        _format_github_comment(state)
        + "\n\n---\n*Posted automatically by `langgraph-pr-reviewer` GitHub Action.*"
    )
    resp = post_pr_comment(repo, pr_number, body)
    print(f"Posted review comment: {resp.get('html_url', '(no url)')}")


if __name__ == "__main__":
    main()