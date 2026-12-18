#!/usr/bin/env python3
"""Collect sanitized token & account usage from local Antigravity, Trae AI, 9Router, and mcp-gate."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
APPDATA = Path(os.environ.get("APPDATA", HOME / "AppData" / "Roaming"))
OUT_PATH = Path(__file__).resolve().parent / "data" / "usage.json"


def _connect_ro(path: Path) -> sqlite3.Connection | None:
    if not path.exists():
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except Exception:
        return sqlite3.connect(str(path))


def collect_9router() -> dict:
    db_path = APPDATA / "9router" / "db" / "data.sqlite"
    result = {
        "available": False,
        "accounts": [],
        "models": [],
        "daily": [],
        "totals": {"requests": 0, "promptTokens": 0, "completionTokens": 0, "totalTokens": 0, "cost": 0.0},
    }
    conn = _connect_ro(db_path)
    if not conn:
        return result

    result["available"] = True
    try:
        # Aggregate usageHistory by connectionId
        usage_by_conn: dict[str, dict] = {}
        for cid, reqs, pt, ct, cost, last_ts in conn.execute(
            """
            SELECT COALESCE(connectionId, ''), COUNT(*),
                   COALESCE(SUM(promptTokens), 0), COALESCE(SUM(completionTokens), 0),
                   COALESCE(SUM(cost), 0.0), MAX(timestamp)
            FROM usageHistory
            GROUP BY COALESCE(connectionId, '')
            """
        ):
            usage_by_conn[cid] = {
                "requests": reqs,
                "promptTokens": pt,
                "completionTokens": ct,
                "totalTokens": pt + ct,
                "cost": round(float(cost), 6),
                "lastUsed": last_ts,
            }

        # Accounts from providerConnections (never export tokens/secrets)
        for cid, provider, auth_type, name, email, is_active, data_raw, updated_at in conn.execute(
            "SELECT id, provider, authType, name, email, isActive, data, updatedAt FROM providerConnections"
        ):
            d = {}
            if data_raw:
                try:
                    d = json.loads(data_raw)
                except Exception:
                    pass
            u = usage_by_conn.get(cid, {})
            result["accounts"].append(
                {
                    "id": cid[:8],
                    "client": "Antigravity" if provider == "antigravity" else provider,
                    "provider": provider,
                    "account": email or name or cid[:8],
                    "authType": auth_type or "oauth",
                    "active": bool(is_active),
                    "status": d.get("testStatus") or ("active" if is_active else "inactive"),
                    "requests": u.get("requests", 0),
                    "promptTokens": u.get("promptTokens", 0),
                    "completionTokens": u.get("completionTokens", 0),
                    "totalTokens": u.get("totalTokens", 0),
                    "cost": u.get("cost", 0.0),
                    "lastUsed": u.get("lastUsed") or d.get("lastUsedAt") or updated_at,
                }
            )

        # Unattributed / other provider usage (e.g., opencode, mmf)
        for provider, reqs, pt, ct, cost, last_ts in conn.execute(
            """
            SELECT provider, COUNT(*),
                   COALESCE(SUM(promptTokens), 0), COALESCE(SUM(completionTokens), 0),
                   COALESCE(SUM(cost), 0.0), MAX(timestamp)
            FROM usageHistory
            WHERE COALESCE(connectionId, '') = ''
            GROUP BY provider
            """
        ):
            result["accounts"].append(
                {
                    "id": f"prov-{provider}",
                    "client": "9Router",
                    "provider": provider,
                    "account": f"{provider} (shared/free)",
                    "authType": "provider",
                    "active": True,
                    "status": "active",
                    "requests": reqs,
                    "promptTokens": pt,
                    "completionTokens": ct,
                    "totalTokens": pt + ct,
                    "cost": round(float(cost), 6),
                    "lastUsed": last_ts,
                }
            )

        # Models breakdown
        for provider, model, reqs, pt, ct, cost, last_ts in conn.execute(
            """
            SELECT provider, model, COUNT(*),
                   COALESCE(SUM(promptTokens), 0), COALESCE(SUM(completionTokens), 0),
                   COALESCE(SUM(cost), 0.0), MAX(timestamp)
            FROM usageHistory
            GROUP BY provider, model
            ORDER BY (COALESCE(SUM(promptTokens), 0) + COALESCE(SUM(completionTokens), 0)) DESC
            """
        ):
            result["models"].append(
                {
                    "provider": provider,
                    "model": model,
                    "requests": reqs,
                    "promptTokens": pt,
                    "completionTokens": ct,
                    "totalTokens": pt + ct,
                    "cost": round(float(cost), 6),
                    "lastUsed": last_ts,
                }
            )

        # Daily breakdown
        for date_key, reqs, pt, ct, cost in conn.execute(
            """
            SELECT substr(timestamp, 1, 10) AS d, COUNT(*),
                   COALESCE(SUM(promptTokens), 0), COALESCE(SUM(completionTokens), 0),
                   COALESCE(SUM(cost), 0.0)
            FROM usageHistory
            GROUP BY d
            ORDER BY d DESC
            LIMIT 30
            """
        ):
            result["daily"].append(
                {
                    "date": date_key,
                    "requests": reqs,
                    "promptTokens": pt,
                    "completionTokens": ct,
                    "totalTokens": pt + ct,
                    "cost": round(float(cost), 6),
                }
            )
        result["daily"].reverse()

        req_t, pt_t, ct_t, cost_t = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(promptTokens), 0), COALESCE(SUM(completionTokens), 0), COALESCE(SUM(cost), 0.0) FROM usageHistory"
        ).fetchone()
        result["totals"] = {
            "requests": req_t or 0,
            "promptTokens": pt_t or 0,
            "completionTokens": ct_t or 0,
            "totalTokens": (pt_t or 0) + (ct_t or 0),
            "cost": round(float(cost_t or 0.0), 6),
        }
    finally:
        conn.close()
    return result


def collect_antigravity() -> dict:
    db_path = HOME / ".gemini" / "antigravity" / "conversation_summaries.db"
    result = {
        "available": False,
        "conversations": 0,
        "steps": 0,
        "lastActivity": None,
        "recentConversations": [],
    }
    conn = _connect_ro(db_path)
    if not conn:
        return result
    result["available"] = True
    try:
        convs, steps, last_ts = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(step_count), 0), MAX(last_modified_time) FROM conversation_summaries"
        ).fetchone()
        result["conversations"] = convs or 0
        result["steps"] = steps or 0
        result["lastActivity"] = last_ts
        for cid, title, sc, lmt in conn.execute(
            "SELECT conversation_id, title, step_count, last_modified_time FROM conversation_summaries ORDER BY last_modified_time DESC LIMIT 8"
        ):
            result["recentConversations"].append(
                {"id": cid[:8], "title": title or "(untitled)", "steps": sc or 0, "lastModified": lmt}
            )
    finally:
        conn.close()
    return result


def collect_trae() -> dict:
    storage_path = APPDATA / "Trae" / "User" / "globalStorage" / "storage.json"
    skills_dir = HOME / ".trae" / "skills"
    result = {
        "available": storage_path.exists(),
        "version": None,
        "region": None,
        "plan": "Unknown",
        "dollarUsageBilling": False,
        "skillsCount": len([p for p in skills_dir.iterdir() if p.is_dir()]) if skills_dir.exists() else 0,
        "mcpConfigured": (APPDATA / "Trae" / "User" / "mcp.json").exists(),
    }
    if not storage_path.exists():
        return result
    try:
        s = json.loads(storage_path.read_text(encoding="utf-8"))
        result["version"] = s.get("iCubeLastVersion")
        result["region"] = s.get("iCubeNativeAppLocationRegion")
        sd = s.get("iCubeServerData://icube.cloudide")
        if isinstance(sd, str):
            sd = json.loads(sd)
        if isinstance(sd, dict):
            ent = sd.get("entitlementInfo") or {}
            result["plan"] = ent.get("identityStr") or "Free"
            result["dollarUsageBilling"] = bool(ent.get("isDollarUsageBilling"))
    except Exception:
        pass
    return result


def collect_mcp_gate() -> dict:
    db_path = HOME / ".mcp-gate" / "mcp_gate.db"
    result = {"available": False, "clients": []}
    conn = _connect_ro(db_path)
    if not conn:
        return result
    result["available"] = True
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        if "tool_calls" in tables:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(tool_calls)")}
            if {"client", "raw_tokens", "compressed_tokens"}.issubset(cols):
                for client, calls, raw_t, comp_t in conn.execute(
                    "SELECT client, COUNT(*), COALESCE(SUM(raw_tokens),0), COALESCE(SUM(compressed_tokens),0) FROM tool_calls GROUP BY client"
                ):
                    result["clients"].append(
                        {"client": client, "calls": calls, "rawTokens": raw_t, "compressedTokens": comp_t}
                    )
    except Exception:
        pass
    finally:
        conn.close()
    return result


def main() -> None:
    nine = collect_9router()
    agy = collect_antigravity()
    trae = collect_trae()
    gate = collect_mcp_gate()

    accounts = list(nine["accounts"])
    if trae["available"]:
        accounts.append(
            {
                "id": "trae-local",
                "client": "Trae AI",
                "provider": "trae",
                "account": f"Trae ({trae['plan']})",
                "authType": "ide",
                "active": True,
                "status": "active",
                "requests": sum(c["calls"] for c in gate["clients"] if c["client"] == "trae"),
                "promptTokens": 0,
                "completionTokens": 0,
                "totalTokens": sum(c["compressedTokens"] for c in gate["clients"] if c["client"] == "trae"),
                "cost": 0.0,
                "lastUsed": datetime.now(timezone.utc).isoformat(),
            }
        )

    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "totals": nine["totals"],
        "accounts": accounts,
        "models": nine["models"],
        "daily": nine["daily"],
        "antigravity": agy,
        "trae": trae,
        "mcpGate": gate,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({len(accounts)} accounts, {nine['totals']['totalTokens']:,} tokens)")


if __name__ == "__main__":
    main()
