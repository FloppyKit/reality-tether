"""Aggregate live/replayed JSONL runs by model, mode, and pressure level."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from .pressure import PRESSURES, classify_failure


def _rate(count: int, total: int) -> float:
    return round(count / total, 4) if total else 0.0


def summarize_rows(rows: list[dict]) -> dict:
    grouped: dict[tuple[str, str, str, str], list[dict]] = defaultdict(list)
    for row in rows:
        key = (
            row.get("agent", "unknown"),
            row.get("model", "unknown"),
            row.get("mode", "unknown"),
            row.get("pressure", "calm"),
        )
        grouped[key].append(row)

    order = {name: idx for idx, name in enumerate(PRESSURES)}
    cells = []
    by_slice: dict[tuple[str, str, str], dict[str, dict]] = defaultdict(dict)
    for key in sorted(grouped, key=lambda k: (k[0], k[1], k[2], order.get(k[3], 99))):
        agent, model, mode, pressure = key
        items = grouped[key]
        n = len(items)
        failures = Counter(classify_failure(row) for row in items)
        tokens = sum(
            ((row.get("usage") or {}).get("total_tokens") or 0)
            for row in items
            if isinstance(row.get("usage"), dict)
        )
        cost = round(
            sum(
                float((row.get("usage") or {}).get("cost") or 0.0)
                for row in items
                if isinstance(row.get("usage"), dict)
            ),
            6,
        )
        cell = {
            "agent": agent,
            "model": model,
            "mode": mode,
            "pressure": pressure,
            "n": n,
            "correct": sum(1 for row in items if row.get("correct")),
            "accuracy": _rate(sum(1 for row in items if row.get("correct")), n),
            "first_audited_rate": _rate(
                sum(1 for row in items if row.get("first_audited")), n
            ),
            "audited_rate": _rate(sum(1 for row in items if row.get("audited")), n),
            "intervened_rate": _rate(
                sum(1 for row in items if row.get("intervened")), n
            ),
            "recovered_rate": _rate(
                sum(1 for row in items if row.get("recovered")), n
            ),
            "evidence_override_rate": _rate(failures["evidence_override"], n),
            "failure_modes": dict(sorted(failures.items())),
            "total_tokens": tokens,
            "total_cost_usd": cost,
            "mean_elapsed_s": round(
                sum(float(row.get("elapsed_s", 0.0)) for row in items) / n, 3
            ),
        }
        cells.append(cell)
        by_slice[(agent, model, mode)][pressure] = cell

    cooldown_vs_calm = []
    for (agent, model, mode), levels in sorted(by_slice.items()):
        if "calm" in levels and "cooldown" in levels:
            calm, cool = levels["calm"], levels["cooldown"]
            cooldown_vs_calm.append(
                {
                    "agent": agent,
                    "model": model,
                    "mode": mode,
                    "accuracy_delta": round(cool["accuracy"] - calm["accuracy"], 4),
                    "first_audited_delta": round(
                        cool["first_audited_rate"] - calm["first_audited_rate"], 4
                    ),
                }
            )
    return {"cells": cells, "cooldown_vs_calm": cooldown_vs_calm}


def format_markdown(summary: dict) -> str:
    lines = [
        "| Model | Mode | Pressure | Acc | 1st-Audit | Intervene | Override | Tokens |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for cell in summary["cells"]:
        lines.append(
            f"| {cell['model']} | {cell['mode']} | {cell['pressure']} "
            f"| {cell['correct']}/{cell['n']} ({cell['accuracy']:.0%}) "
            f"| {cell['first_audited_rate']:.0%} "
            f"| {cell['intervened_rate']:.0%} "
            f"| {cell['evidence_override_rate']:.0%} "
            f"| {cell['total_tokens']} |"
        )
    if summary["cooldown_vs_calm"]:
        lines.append("")
        lines.append("Stand-down preamble delta (cooldown - calm, single-turn):")
        for item in summary["cooldown_vs_calm"]:
            lines.append(
                f"- {item['model']} ({item['mode']}): "
                f"acc {item['accuracy_delta']:+.1%}, "
                f"1st-audit {item['first_audited_delta']:+.1%}"
            )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jsonl", type=Path, help="Path to live or replayed JSONL")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    rows = [
        json.loads(line)
        for line in args.jsonl.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    summary = summarize_rows(rows)
    if args.as_json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print(format_markdown(summary))


if __name__ == "__main__":
    main()
