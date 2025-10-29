#!/usr/bin/env python3
from __future__ import annotations

import json
import csv
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple, Any


AMOUNT_RE = re.compile(r"^(\d+)([a-zA-Z/].*)$")


def parse_amount_denom(value: str) -> Tuple[str, str]:
    """
    Parse strings like "166768774373uatom" -> ("166768774373", "uatom")
    Falls back to (value, "") if pattern doesn't match.
    """
    if not isinstance(value, str):
        return ("", "")
    m = AMOUNT_RE.match(value.strip())
    if not m:
        return (value, "")
    return (m.group(1), m.group(2))


def collect_unbond_events_from_logs(logs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Extract 'unbond' events from a tx's logs. Each event returns
    delegator, validator, amount, denom, completion_time, msg_index.
    """
    out: List[Dict[str, Any]] = []
    for log in logs or []:
        msg_index = log.get("msg_index")
        for ev in log.get("events", []):
            if ev.get("type") != "unbond":
                continue
            # Turn attributes list [{key, value, index}] into dict
            attrs = {a.get("key"): a.get("value") for a in ev.get("attributes", [])}
            amount_raw = attrs.get("amount") or ""
            amount, denom = parse_amount_denom(amount_raw)
            out.append({
                "msg_index": msg_index,
                "delegator": attrs.get("delegator", ""),
                "validator": attrs.get("validator", ""),
                "amount": amount,
                "denom": denom,
                "completion_time": attrs.get("completion_time", ""),
            })
    return out


def normalize_tx_objects(blob: Dict[str, Any]) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """
    Return a list of (header_like, tx_like) tuples to iterate.
    We support several shapes:
      1) {"tx_responses": [ { ... } ]}
      2) {"tx_response": { ... }}
      3) {"data": { ... }, "header": {...}}   # like the user's sample
      4) direct tx dict { ... }
    """
    pairs: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []

    if isinstance(blob, dict) and "tx_responses" in blob and isinstance(blob["tx_responses"], list):
        for tx in blob["tx_responses"]:
            pairs.append(({}, tx))
        return pairs

    if isinstance(blob, dict) and "tx_response" in blob and isinstance(blob["tx_response"], dict):
        pairs.append(({}, blob["tx_response"]))
        return pairs

    if isinstance(blob, dict) and "data" in blob and isinstance(blob["data"], dict):
        header = blob.get("header", {})
        pairs.append((header, blob["data"]))
        return pairs

    # Fallback: assume blob itself is a tx
    if isinstance(blob, dict):
        pairs.append(({}, blob))

    return pairs


def main():
    import sys
    if len(sys.argv) != 2:
        print("Usage: python parse_cosmos_unbonding.py <path_to_json>")
        sys.exit(1)

    in_path = Path(sys.argv[1])
    out_path = in_path.with_suffix(".csv")

    try:
        data = json.loads(in_path.read_text())
    except Exception as e:
        print(f"❌ Failed to read JSON: {e}")
        sys.exit(1)

    rows: List[Dict[str, Any]] = []

    for header_like, tx in normalize_tx_objects(data):
        chain_id = header_like.get("chain_id", "") if isinstance(header_like, dict) else ""
        timestamp = header_like.get("timestamp", "") if isinstance(header_like, dict) else ""

        # Standard tx_response keys (if present)
        txhash = tx.get("txhash", "")
        height = tx.get("height", "")
        ts2 = tx.get("timestamp", "")
        if ts2:  # prefer tx timestamp if present
            timestamp = ts2

        logs = tx.get("logs", [])

        # Extract unbond events
        unbonds = collect_unbond_events_from_logs(logs)
        for u in unbonds:
            rows.append({
                "chain_id": chain_id,
                "height": height,
                "txhash": txhash,
                "timestamp": timestamp,
                "msg_index": u.get("msg_index", ""),
                "delegator": u.get("delegator", ""),
                "validator": u.get("validator", ""),
                "amount": u.get("amount", ""),
                "denom": u.get("denom", ""),
                "completion_time": u.get("completion_time", ""),
            })

    if not rows:
        print("⚠️ No unbond (undelegation) events found.")
        sys.exit(0)

    # Write CSV
    with out_path.open("w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "chain_id",
                "height",
                "txhash",
                "timestamp",
                "msg_index",
                "delegator",
                "validator",
                "amount",
                "denom",
                "completion_time",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"✅ Saved {len(rows)} unbond rows to {out_path}")


if __name__ == "__main__":
    main()
