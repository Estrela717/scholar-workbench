"""Check the local review service, or opt in to a specific configured HTTPS host.
Never send credentials to redirects, to an old hostname or to a client-supplied URL.
"""

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def probe(host="", temporary=False):
    if temporary and host:
        raise SystemExit("Select exactly one mode")
    if temporary:
        state = json.loads((ROOT / "runtime/temporary-review.json").read_text(encoding="utf8"))
        url = state.get("review", "")
        if not state.get("ephemeral") or not re.fullmatch(
            r"https://[a-z0-9-]{1,63}\.trycloudflare\.com/review", url
        ):
            raise SystemExit("There is no active preview")
        # Only check the public login page for ephemeral URLs. A stale URL should
        # never receive a stored password. Verify credentials in the browser.
        with httpx.Client(timeout=30, trust_env=False, follow_redirects=False) as client:
            response = client.get(url).raise_for_status()
            assert "进入评审空间" in response.text
            print("Remote login page reachable. Verify the live address and sign in manually.")
            return
    if host and not re.fullmatch(r"(?:[0-9a-z][0-9a-z-]{0,62}\.)+[a-z]{2,63}", host):
        raise SystemExit("Only a plain DNS hostname is accepted.")
    base = "https://" + host if host else "http://127.0.0.1:8776"
    with httpx.Client(base_url=base, timeout=60, follow_redirects=False, trust_env=False) as client:
        assert client.get("/api/documents").status_code == 401
        assert "进入评审空间" in client.get("/review").raise_for_status().text
        if host:
            print("HTTPS and login protection verified. Enter credentials manually for final inspection.")
            return
        secret = json.loads((ROOT / "runtime/national-review.json").read_text(encoding="utf8"))
        res = client.post("/review", data=secret, headers={"Origin": base})
        assert res.status_code == 303 and res.headers["location"] == "/"
        health = client.get("/api/health").raise_for_status().json()
        assert not health["local_only"]
        docs = client.get("/api/documents?compact=true").raise_for_status().json()
        credits = client.get("/api/review/sources").raise_for_status().json()
        assert {d["filename"][:-4] for d in docs} == {r["id"] for r in credits}
        assert all(r["license"] == "https://creativecommons.org/licenses/by/4.0/" for r in credits)
        assert client.post("/api/documents", content="").status_code == 403
        result = {
            "tested": datetime.now(timezone.utc).isoformat(),
            "address": "loopback",
            "protected": True,
            "library": len(docs),
            "indexed": sum(d["indexed_chunks"] for d in docs),
            "pages": sum(d["page_count"] for d in docs),
            "credits": len(credits),
        }
        assert client.post("/review/logout", data={"confirm": "yes"}).status_code == 303
        assert client.get("/api/status").status_code == 401
        out = ROOT / "artifacts/national/review-login.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2), encoding="utf8")
        print(result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--host", default="")
    cli.add_argument("--temporary", action="store_true")
    args = cli.parse_args()
    probe(args.host, args.temporary)
