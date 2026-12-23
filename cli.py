import json
import sys
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from graph import CHECKPOINT_DB, build_graph

SAMPLE_DIFF = """diff --git a/auth.py b/auth.py
+++ b/auth.py
@@ -10,6 +10,11 @@
 def login(username, password):
+    query = f"SELECT * FROM users WHERE name = '{username}'"
+    try:
+        return db.execute(query)
+    except:
+        return None
"""


def main():
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python cli.py start <pr-id>")
        print("  python cli.py resume <pr-id> <approve|reject>")
        return

    action = sys.argv[1]
    pr_id = sys.argv[2] if len(sys.argv) >= 3 else "pr-42"
    config = {"configurable": {"thread_id": pr_id}}

    CHECKPOINT_DB.parent.mkdir(parents=True, exist_ok=True)
    with SqliteSaver.from_conn_string(str(CHECKPOINT_DB)) as checkpointer:
        app = build_graph(checkpointer)

        if action == "start":
            result = app.invoke(
                {
                    "pr_id": pr_id,
                    "diff_text": SAMPLE_DIFF,
                    "static_flags": [],
                    "risk_level": "medium",
                    "proposed_comment": "",
                    "decision": "",
                    "final_status": "",
                },
                config=config,
            )
            if "__interrupt__" in result:
                payload = result["__interrupt__"][0].value
                print("\n=== PAUSED FOR HUMAN APPROVAL (saved to SQLite) ===")
                print(json.dumps(payload, indent=2))
                print(f"\nProcess exiting now. Resume anytime with:")
                print(f"  python cli.py resume {pr_id} approve")
                print(f"  python cli.py resume {pr_id} reject")
            else:
                print("Finished:", result["final_status"])

        elif action == "resume":
            decision = sys.argv[3] if len(sys.argv) >= 4 else "reject"
            result = app.invoke(Command(resume=decision), config=config)
            print(f"\n=== RESUMED {pr_id} ===")
            print(f"Decision:     {result['decision']}")
            print(f"Final status: {result['final_status']}")
        else:
            print(f"Unknown action: {action}")


if __name__ == "__main__":
    main()