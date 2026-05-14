"""Invoke a dashboard agent job over HTTP (CI / one-liner).

Example::

    python -m legacy_modernizer.run_web_job \\
        --base-url http://127.0.0.1:8765 \\
        --repo-id <uuid> \\
        --kind run_cycle

Polls until the job completes. The repo must exist in ``MODERNIZER_WEB_DATA`` on the server.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--base-url",
        default="http://127.0.0.1:8765",
        help="API root (no trailing slash)",
    )
    p.add_argument("--repo-id", required=True)
    p.add_argument(
        "--kind",
        default="run_cycle",
        choices=("first_start", "run_cycle", "discover", "worker", "governance"),
    )
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    base = args.base_url.rstrip("/")
    start_url = f"{base}/api/dashboard/repos/{args.repo_id}/agent-jobs"
    payload = {
        "kind": args.kind,
        "dry_run": args.dry_run,
        "skip_governance": False,
        "skip_discover": False,
    }
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        start_url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            start = json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        print(e.read().decode(), file=sys.stderr)
        raise SystemExit(e.code) from e

    job_id = start.get("job_id")
    if not job_id:
        print(start, file=sys.stderr)
        raise SystemExit("missing job_id")

    poll_url = f"{base}/api/dashboard/repos/{args.repo_id}/agent-jobs/{job_id}"
    for _ in range(720):
        with urllib.request.urlopen(poll_url, timeout=60) as resp:
            st = json.loads(resp.read().decode())
        if st.get("status") in ("completed", "failed"):
            print(json.dumps(st, indent=2))
            raise SystemExit(0 if st.get("status") == "completed" else 1)
        time.sleep(1.0)

    print("timeout", file=sys.stderr)
    raise SystemExit(2)


if __name__ == "__main__":
    main()
