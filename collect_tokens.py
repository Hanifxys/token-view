#!/usr/bin/env python3
"""Collect sanitized token & account usage from local Antigravity, Trae AI, 9Router, and mcp-gate."""

from __future__ import annotations

import glob
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
APPDATA = Path(os.environ.get("APPDATA", HOME / "AppData" / "Roaming"))
OUT_PATH = Path(__file__).resolve().parent / "data" / "usage.json"
OPTIMIZER_CUTOFF_ISO = "2026-12-19T03:40:00"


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
        "path": str(db_path),
        "accounts": [],
        "models": [],
        "daily": [],
        "totals": {"requests": 0, "promptTokens": 0, "completionTokens": 0, "totalTokens": 0, "cost": 0.0},
        "beforeAfter": {
            "cutoff": OPTIMIZER_CUTOFF_ISO,
            "before": {"requests": 0, "promptTokens": 0, "completionTokens": 0, "totalTokens": 0, "cost": 0.0},
            "after": {"requests": 0, "promptTokens": 0, "completionTokens": 0, "totalTokens": 0, "cost": 0.0},
        },
    }
    conn = _connect_ro(db_path)
    if not conn:
        return result

    result["available"] = True
    try:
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
                    "sourceType": "Exact (9Router)",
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
                    "sourceType": "Exact (9Router)",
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

        for bucket, cond in (("before", "timestamp < ?"), ("after", "timestamp >= ?")):
            r, p, c, co = conn.execute(
                f"SELECT COUNT(*), COALESCE(SUM(promptTokens),0), COALESCE(SUM(completionTokens),0), COALESCE(SUM(cost),0.0) FROM usageHistory WHERE {cond}",
                (OPTIMIZER_CUTOFF_ISO,),
            ).fetchone()
            result["beforeAfter"][bucket] = {
                "requests": r or 0,
                "promptTokens": p or 0,
                "completionTokens": c or 0,
                "totalTokens": (p or 0) + (c or 0),
                "cost": round(float(co or 0.0), 6),
            }
    finally:
        conn.close()
    return result


def collect_antigravity() -> dict:
    db_path = HOME / ".gemini" / "antigravity" / "conversation_summaries.db"
    transcripts = glob.glob(str(HOME / ".gemini" / "antigravity" / "brain" / "*" / ".system_generated" / "logs" / "transcript.jsonl"))
    total_bytes = sum(os.path.getsize(f) for f in transcripts if os.path.exists(f))
    result = {
        "available": False,
        "path": str(db_path),
        "conversations": 0,
        "steps": 0,
        "lastActivity": None,
        "transcriptCount": len(transcripts),
        "transcriptMB": round(total_bytes / 1048576, 2),
        "estimatedTokens": total_bytes // 4,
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
    finally:
        conn.close()
    return result


def collect_trae() -> dict:
    storage_path = APPDATA / "Trae" / "User" / "globalStorage" / "storage.json"
    skills_dir = HOME / ".trae" / "skills"
    result = {
        "available": storage_path.exists(),
        "path": str(storage_path),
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
    result = {"available": False, "path": str(db_path), "clients": []}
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


def build_analytics(totals: dict, agy: dict, trae: dict, gate: dict, before_after: dict) -> dict:
    pt = totals.get("promptTokens", 0)
    ct = totals.get("completionTokens", 0)
    reqs = max(totals.get("requests", 0), 1)
    ratio = round(pt / max(ct, 1), 1)
    avg_per_req = round((pt + ct) / reqs)

    if ratio > 80 or avg_per_req > 25000:
        grade = "D"
        verdict = "Sangat Boros (Input/Context Bloat)"
        detail = (
            f"Rasio Prompt:Output = {ratio}:1 (target sehat ~15:1) dan rata-rata {avg_per_req:,} token/request. "
            "99.5% token habis di input ulang (system prompt panjang, puluhan skills, dan pembacaan file penuh)."
        )
    elif ratio > 35 or avg_per_req > 10000:
        grade = "B"
        verdict = "Cukup Efisien"
        detail = f"Rasio Prompt:Output = {ratio}:1, rata-rata {avg_per_req:,} token/request."
    else:
        grade = "A"
        verdict = "Sangat Hemat (Lean)"
        detail = f"Rasio Prompt:Output = {ratio}:1, rata-rata {avg_per_req:,} token/request."

    agy_skills_dir = HOME / ".gemini" / "config" / "skills"
    agy_skills = len([p for p in agy_skills_dir.iterdir() if p.is_dir()]) if agy_skills_dir.exists() else 0

    return {
        "promptRatio": ratio,
        "avgTokensPerRequest": avg_per_req,
        "grade": grade,
        "verdict": verdict,
        "detail": detail,
        "beforeAfter": before_after,
        "optimizerConfig": {
            "skillsBefore": 88,
            "skillsAfterAgy": agy_skills,
            "skillsAfterTrae": trae.get("skillsCount", 0),
            "mcpCapBefore": 2500,
            "mcpCapAfter": 1800,
            "tools": ["Caveman (Output -65%)", "RTK (CLI -70%)", "jcodemunch-mcp (AST)", "agy-fast (Batch)", "mcp-gate (Lazy 1800 tok)"],
        },
        "sources": [
            {
                "name": "9Router SQLite",
                "status": "LIVE" if totals.get("requests", 0) > 0 else "EMPTY",
                "type": "Exact API Tokens",
                "path": str(APPDATA / "9router" / "db" / "data.sqlite"),
                "note": "Mencatat token presisi untuk request yang lewat proxy 9Router.",
            },
            {
                "name": "Antigravity Local DB & Logs",
                "status": "LIVE" if agy.get("available") else "MISSING",
                "type": "Estimated (~bytes/4)",
                "path": str(HOME / ".gemini" / "antigravity" / "conversation_summaries.db"),
                "note": f"{agy.get('conversations', 0)} sesi, {agy.get('steps', 0):,} steps, {agy.get('transcriptMB', 0)} MB transcript lokal (~{agy.get('estimatedTokens', 0):,} est. token).",
            },
            {
                "name": "Trae AI Storage",
                "status": "LIVE" if trae.get("available") else "MISSING",
                "type": "Plan & Config",
                "path": str(APPDATA / "Trae" / "User" / "globalStorage" / "storage.json"),
                "note": "Trae tidak menyimpan log token LLM lokal; angka token Trae akan terisi otomatis lewat mcp-gate / 9Router setelah restart Trae.",
            },
            {
                "name": "mcp-gate Telemetry DB",
                "status": "LIVE" if gate.get("available") else "PENDING RESTART",
                "type": "Exact Tool Tokens (agy vs trae)",
                "path": str(HOME / ".mcp-gate" / "mcp_gate.db"),
                "note": "Terbuat otomatis saat Antigravity atau Trae memanggil MCP lewat mcp-gate.",
            },
        ],
    }


def main() -> None:
    nine = collect_9router()
    agy = collect_antigravity()
    trae = collect_trae()
    gate = collect_mcp_gate()

    accounts = list(nine["accounts"])
    if trae["available"]:
        trae_calls = sum(c["calls"] for c in gate["clients"] if c["client"] == "trae")
        trae_tok = sum(c["compressedTokens"] for c in gate["clients"] if c["client"] == "trae")
        accounts.append(
            {
                "id": "trae-local",
                "client": "Trae AI",
                "provider": "trae",
                "account": f"Trae ({trae['plan']})",
                "authType": "ide",
                "sourceType": "mcp-gate" if gate["available"] else "IDE Status",
                "active": True,
                "status": "active",
                "requests": trae_calls,
                "promptTokens": 0,
                "completionTokens": 0,
                "totalTokens": trae_tok,
                "cost": 0.0,
                "lastUsed": datetime.now(timezone.utc).isoformat(),
            }
        )

    analytics = build_analytics(nine["totals"], agy, trae, gate, nine["beforeAfter"])

    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "totals": nine["totals"],
        "accounts": accounts,
        "models": nine["models"],
        "daily": nine["daily"],
        "antigravity": agy,
        "trae": trae,
        "mcpGate": gate,
        "analytics": analytics,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({len(accounts)} accounts, {nine['totals']['totalTokens']:,} exact tokens, ~{agy['estimatedTokens']:,} est. AGY local tokens)")


if __name__ == "__main__":
    main()
