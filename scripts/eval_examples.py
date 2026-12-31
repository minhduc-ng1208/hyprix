#!/usr/bin/env python3
"""Aggregate Track 2 Harbor job results into a markdown table and eval_report.json."""

from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any


def _extract_reward(result: dict[str, Any]) -> float:
    verifier = result.get("verifier_result") or {}
    rewards = verifier.get("rewards") or {}
    if isinstance(rewards, dict) and "reward" in rewards:
        return float(rewards["reward"])
    if "reward" in result and result["reward"] is not None:
        return float(result["reward"])
    return 0.0


def _extract_duration_sec(result: dict[str, Any]) -> float:
    for key in ("duration_sec", "elapsed_sec"):
        if key in result and isinstance(result[key], (int, float)):
            return float(result[key])
    trial_stats = result.get("agent_result") or {}
    if isinstance(trial_stats, dict) and isinstance(trial_stats.get("duration_sec"), (int, float)):
        return float(trial_stats["duration_sec"])
    return 0.0


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)
    return ordered[idx]


def analyze_job(job_dir: Path) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    by_domain: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for trial_dir in sorted(p for p in job_dir.iterdir() if p.is_dir()):
        result_path = trial_dir / "result.json"
        if not result_path.exists():
            continue
        result = json.loads(result_path.read_text(encoding="utf-8"))
        task_name = str(result.get("task_name") or trial_dir.name)
        domain = task_name.split(".")[0] if "." in task_name else "unknown"
        reward = _extract_reward(result)
        duration = _extract_duration_sec(result)
        exc_info = result.get("exception_info") or {}
        error_class = exc_info.get("exception_type") if isinstance(exc_info, dict) else None

        traj_path = trial_dir / "agent" / "trajectory.json"
        steps = 0
        total_tokens = 0
        has_traj = traj_path.exists()
        if has_traj:
            traj = json.loads(traj_path.read_text(encoding="utf-8"))
            steps = len(traj.get("steps") or [])
            total_tokens = int(traj.get("total_tokens") or 0)

        row = {
            "task": task_name,
            "domain": domain,
            "reward": reward,
            "steps": steps,
            "total_tokens": total_tokens,
            "duration_sec": round(duration, 2),
            "has_trajectory": has_traj,
            "error_class": error_class,
        }
        rows.append(row)
        by_domain[domain].append(row)

    n = len(rows)
    passed = sum(1 for r in rows if r["reward"] >= 1.0)
    total_tokens = sum(r["total_tokens"] for r in rows)
    mean_reward = (sum(r["reward"] for r in rows) / n) if n else 0.0
    durations = [r["duration_sec"] for r in rows]

    domain_summary = {
        dom: {
            "count": len(items),
            "passed": sum(1 for i in items if i["reward"] >= 1.0),
            "mean_reward": round(sum(i["reward"] for i in items) / len(items), 4),
            "tokens": sum(i["total_tokens"] for i in items),
        }
        for dom, items in sorted(by_domain.items())
    }

    return {
        "job_dir": str(job_dir),
        "task_count": n,
        "passed": passed,
        "pass_rate": round((passed / n) if n else 0.0, 4),
        "mean_reward": round(mean_reward, 4),
        "total_tokens": total_tokens,
        "mean_tokens": round((total_tokens / n) if n else 0.0, 1),
        "p95_duration_sec": round(_p95(durations), 2),
        "domains": domain_summary,
        "tasks": rows,
    }


def print_markdown(report: dict[str, Any]) -> None:
    print(f"# Eval Report: `{report['job_dir']}`")
    print(
        f"- Tasks: {report['passed']}/{report['task_count']} passed "
        f"({report['pass_rate'] * 100:.1f}%), mean reward: {report['mean_reward']:.3f}"
    )
    print(
        f"- Tokens: {report['total_tokens']:,} total ({report['mean_tokens']:,.1f}/task), "
        f"p95 duration: {report['p95_duration_sec']:.1f}s\n"
    )
    print("| Task | Domain | Reward | Steps | Tokens | Duration (s) | Trajectory | Error |")
    print("|---|---|---:|---:|---:|---:|---|---|")
    for r in report["tasks"]:
        print(
            f"| {r['task']} | {r['domain']} | {r['reward']:.2f} | {r['steps']} | "
            f"{r['total_tokens']:,} | {r['duration_sec']:.1f} | "
            f"{'OK' if r['has_trajectory'] else 'MISSING'} | {r['error_class'] or '-'} |"
        )


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Usage: python scripts/eval_examples.py <job_dir> [output_json]", file=sys.stderr)
        return 2
    job_dir = Path(argv[1])
    if not job_dir.is_dir():
        print(f"Error: job directory not found: {job_dir}", file=sys.stderr)
        return 1
    out_path = Path(argv[2]) if len(argv) >= 3 else Path("eval_report.json")
    report = analyze_job(job_dir)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print_markdown(report)
    print(f"\nSaved JSON report to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
