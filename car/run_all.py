"""Run every CAR experiment with reproducible quick, medium, or full profiles.

The default medium profile is designed for a workstation campaign: experiments
run sequentially, every instance has a time limit, expensive exact routines are
bounded, completed experiments can be resumed, and a JSON manifest records all
commands and outcomes.

Recommended command from the repository root:

    python car/run_all.py --profile medium

If a campaign is interrupted, rerun the same command with ``--resume``.

Use ``--dry-run`` to inspect commands and ``--list`` to inspect profiles.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

EXPERIMENTS = {
    "ratio": {
        "script": "car_ratio.py", "output": "car_ratio.json",
        "quick": ["--quick", "--max-n", "5000"],
        "medium": ["--quick", "--max-n", "200"],
    },
    "scaling": {
        "script": "car_scaling.py", "output": "car_scaling.json",
        "quick": ["--quick", "--max-n", "8000", "--no-breakdown"],
        "medium": ["--quick", "--min-n", "50", "--max-n", "200", "--reps", "1", "--no-breakdown"],
    },
    "strategies": {
        "script": "car_strategies.py", "output": "car_strategies.json",
        "quick": ["--quick", "--max-n", "5000"],
        "medium": ["--quick", "--max-n", "200"],
    },
    "regular": {
        "script": "car_regular.py", "output": "car_regular.json",
        "quick": ["--quick"],
        "medium": ["--sizes", "50", "100", "200", "--degrees", "3", "4", "6", "8", "--reps", "1", "--exact-n", "0"],
    },
    "bipartite": {
        "script": "car_bipartite.py", "output": "car_bipartite.json",
        "quick": ["--quick", "--max-n", "1000"],
        "medium": ["--medium", "--max-n", "200"],
    },
    "near_bipartite": {
        "script": "car_near_bipartite.py", "output": "car_near_bipartite.json",
        "quick": ["--quick", "--max-n", "1000"],
        "medium": ["--medium", "--max-n", "200"],
    },
    "tripartite": {
        "script": "car_tripartite.py", "output": "car_tripartite.json",
        "quick": ["--quick", "--max-n", "300", "--ilp-time", "5"],
        "medium": ["--max-n", "150", "--ilp-time", "10"],
    },
    "triangle_free": {
        "script": "car_triangle_free.py", "output": "car_triangle_free.json",
        "quick": ["--quick", "--max-n", "5000", "--hill-restarts", "2", "--hill-steps", "30", "--exact-time", "5", "--no-spectral"],
        "medium": ["--quick", "--max-n", "200", "--max-m", "10000", "--hill-restarts", "4", "--hill-steps", "50", "--exact-max-n", "150", "--exact-time", "15", "--lp-max-m", "10000", "--no-spectral"],
    },
    "yes_instances": {
        "script": "car_yes_instances.py", "output": "car_yes_instances.json",
        "quick": ["--quick", "--max-n", "1000", "--exact-time", "5"],
        "medium": ["--quick", "--max-n", "200", "--exact-max-n", "150", "--exact-time", "15"],
    },
    "mechanism": {
        "script": "car_mechanism.py", "output": "car_mechanism.json",
        "quick": ["--quick", "--exact-time", "5"],
        "medium": ["--sizes", "5,10", "--exact-max-n", "80", "--exact-time", "15", "--matching-max-m", "10000"],
    },
}


def command_for(name: str, profile: str, timeout: float) -> list[str]:
    experiment = EXPERIMENTS[name]
    options = [] if profile == "full" else list(experiment[profile])
    return [sys.executable, str(HERE / experiment["script"]), *options, "--timeout", str(timeout)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("quick", "medium", "full"), default="medium")
    parser.add_argument("--only", nargs="+", choices=list(EXPERIMENTS))
    parser.add_argument("--skip", nargs="+", choices=list(EXPERIMENTS), default=[])
    parser.add_argument("--timeout", type=float, default=120.0, help="per-instance limit in seconds")
    parser.add_argument("--resume", action="store_true", help="skip experiments whose JSON output already exists")
    parser.add_argument("--force", action="store_true", help="rerun selected experiments even with --resume")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--stop-on-error", action="store_true")
    args = parser.parse_args()

    if args.list:
        for name, experiment in EXPERIMENTS.items():
            print(f"{name:15} {experiment['script']:24} output={experiment['output']}")
            print(f"  quick:  {' '.join(experiment['quick'])}")
            print(f"  medium: {' '.join(experiment['medium'])}")
        return

    names = [name for name in (args.only or list(EXPERIMENTS)) if name not in args.skip]
    records = []
    failures = []
    campaign_started = time.time()
    for name in names:
        experiment = EXPERIMENTS[name]
        output = HERE / experiment["output"]
        command = command_for(name, args.profile, args.timeout)
        freshness_inputs = [Path(__file__), HERE / "car_common.py", HERE / experiment["script"],
                            HERE.parent / "varela" / "algorithm.py"]
        # Only files that exist count (the car folder may be used without the repository's package).
        fresh_after = max((path.stat().st_mtime for path in freshness_inputs if path.is_file()), default=0.0)
        resumable = output.exists() and output.stat().st_mtime >= fresh_after
        if args.resume and not args.force and resumable:
            print(f"=== {name}: resumed (existing {output.name})", flush=True)
            records.append({"name": name, "status": "resumed", "seconds": 0.0, "command": command, "output": output.name})
            continue
        print(f"\n=== {name}: {subprocess.list2cmdline(command)}", flush=True)
        if args.dry_run:
            records.append({"name": name, "status": "dry-run", "seconds": 0.0, "command": command, "output": output.name})
            continue
        started = time.time()
        completed = subprocess.run(command, cwd=HERE.parent, check=False)
        elapsed = time.time() - started
        status = "ok" if completed.returncode == 0 and output.exists() else f"failed:{completed.returncode}"
        print(f"=== {name}: {status} in {elapsed:.1f} s", flush=True)
        records.append({"name": name, "status": status, "seconds": elapsed, "command": command, "output": output.name, "output_exists": output.exists()})
        if status != "ok":
            failures.append(name)
            if args.stop_on_error:
                break

    manifest = {
        "profile": args.profile,
        "per_instance_timeout_seconds": args.timeout,
        "started_unix": campaign_started,
        "elapsed_seconds": time.time() - campaign_started,
        "python": sys.executable,
        "records": records,
        "failures": failures,
    }
    (HERE / "run_all_results.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (HERE / "run_all_log.txt").write_text("\n".join(f"{row['name']:15} {row['status']:12} {row['seconds']:9.1f} s" for row in records) + "\n", encoding="utf-8")
    print(f"\nCampaign manifest: {HERE / 'run_all_results.json'}")
    if failures:
        print(f"Failed: {', '.join(failures)}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
