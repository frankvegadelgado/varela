"""Strategy comparison of Varela: which of its seven candidates wins, and what the improvers gain.

``varela.algorithm.find_vertex_cover`` returns ``c7``; every other candidate is a
valid vertex cover too:

    c0  Varela's pruned approximate-minimum-maximal-matching baseline
    c1  color-class pairing I1 I2 | I3 I4
    c2  color-class pairing I1 I3 | I2 I4
    c3  color-class pairing I1 I4 | I2 I3
    c4  (1,2)-swap local search, from the best of c0..c3
    c5  reduce-and-search, from the best of c0..c4
    c6  consensus forcing (votes of c0..c5)
    c7  swap-maximize refinement of c0..c6 (final)

For every instance the script reports

* the **winners among the base candidates** c0..c3 (every candidate attaining the
  smallest size; ties credit every tied candidate, the sole winner is counted
  separately);
* for each of c4, c5, c6 and c7, its **gain** over the smallest of the candidates
  before it (positive: strictly smaller; zero: tie; negative: larger);
* which candidates' refinements attain the final size |c7|;
* the diagnostics of c5 (search and reduction gains) and c6 (rounds, forced
  vertices, the certified lower bound and |C| / lower bound).

Instances: Part A (small graphs, ``car_common.small_instances``) and Part B (the
large families of ``car_common.large_instances``), plus optional edge-list files.
Part B runs in a worker process with a time limit.

Examples, from the repository root (the installed package is not required):

    python car/car_strategies.py --quick --max-n 5000
    python car/car_strategies.py                       # full
    python car/car_strategies.py --refine-budget -1    # unbounded c7 refinement
    python car/car_strategies.py --search-rounds 5 --search-budget 200
    python car/car_strategies.py --dimacs path/to/edge_lists

Outputs (next to the script): car_strategies.csv, car_strategies_summary.csv,
car_strategies.json.
"""

from __future__ import annotations

import argparse
import gc
import json
import random
import time
from pathlib import Path

import networkx as nx

import car_common as cc
from varela.algorithm import (BASE_NAMES, CANDIDATE_NAMES, DEFAULT_REFINE_BUDGET, DEFAULT_SEARCH_BUDGET,
                              DEFAULT_SEARCH_ROUNDS, FINAL_NAME, IMPROVER_NAMES, final_candidates)

BASE = list(BASE_NAMES)                                      # c0..c3
PRE_FINAL = [k for k in CANDIDATE_NAMES if k != FINAL_NAME]  # c0..c6 (input of c7)
#: Every improver, with the candidates it is compared with (all those before it).
REFERENCE: dict[str, list[str]] = {k: [f"c{i}" for i in range(0, int(k[1:]))] for k in IMPROVER_NAMES}
IMPROVERS = list(REFERENCE)

# Set from the command line in main().
REFINE_BUDGET: float | None = DEFAULT_REFINE_BUDGET
SEARCH_ROUNDS: int = DEFAULT_SEARCH_ROUNDS
SEARCH_BUDGET: float = DEFAULT_SEARCH_BUDGET


def _set_limits(limits: dict) -> None:
    """Apply the command-line limits (the worker process starts with the module defaults)."""
    global REFINE_BUDGET, SEARCH_ROUNDS, SEARCH_BUDGET
    REFINE_BUDGET = limits["refine_budget"]
    SEARCH_ROUNDS = limits["search_rounds"]
    SEARCH_BUDGET = limits["search_budget"]


def _large_job(name: str, max_n: int, limits: dict) -> dict:
    """Build Part B instance ``name`` and evaluate it; runs in the worker process."""
    _set_limits(limits)
    for nm, group, build in cc.large_instances(max_n):
        if nm == name:
            return run_instance(name, group, build())
    raise KeyError(name)


def _dimacs_job(path: str, limits: dict) -> dict:
    """Load an edge-list file and evaluate it (an empty dict for a file without edges)."""
    _set_limits(limits)
    G = cc.load_edge_list(Path(path))
    if not G.number_of_edges():
        return {}
    return run_instance(Path(path).name.split(".clq")[0], "DIMACS / edge-list files", G)


def run_instance(name: str, group: str, G: nx.Graph) -> dict:
    G = nx.convert_node_labels_to_integers(G)
    t0 = time.perf_counter()
    info: dict = {}
    cands, refined = final_candidates(G, refine_budget=REFINE_BUDGET, return_refined=True, info=info,
                                      search_rounds=SEARCH_ROUNDS, search_budget=SEARCH_BUDGET)
    elapsed = time.perf_counter() - t0
    sizes = {k: len(cands[k]) for k in CANDIDATE_NAMES}
    for k in CANDIDATE_NAMES:
        v = cands[k]
        if not all(a in v or b in v for a, b in G.edges() if a != b):
            raise AssertionError(f"{name}: candidate {k} is not a vertex cover")
    best = min(sizes[k] for k in BASE)
    winners = [k for k in BASE if sizes[k] == best]
    refined_sizes = {k: len(refined[k]) for k in PRE_FINAL}
    final = sizes[FINAL_NAME]
    gains = {k: min(sizes[x] for x in REFERENCE[k]) - sizes[k] for k in IMPROVERS}
    row = {
        "group": group, "name": name, "n": G.number_of_nodes(), "m": G.number_of_edges(),
        "sizes": sizes, "refined_sizes": refined_sizes,
        "best_base": best, "winners": winners,
        "sole_winner": winners[0] if len(winners) == 1 else None,
        "final": final, "gains": gains,
        "final_from": [k for k in PRE_FINAL if refined_sizes[k] == final],
        "c5_search_gain": info.get("c5_search_gain", 0),
        "c5_reduce_gain": info.get("c5_reduce_gain", 0),
        "c5_rounds_improved": info.get("c5_rounds_improved", 0),
        "c6_rounds_run": info.get("c6_rounds_run", 0),
        "c6_forced": info.get("c6_forced", 0),
        "c6_lower_bound": info.get("c6_lower_bound", 0),
        "c6_certified_ratio": info.get("c6_certified_ratio", 0.0),
        "c0_gain": info.get("improvement_over_c0", 0),
        "two_minus_epsilon_certified": info.get("two_minus_epsilon_certified", False),
        "epsilon_n": info.get("epsilon_n", 0.0),
        "ratio_bound_n": info.get("ratio_bound_n", 2.0),
        "elapsed_seconds": elapsed,
    }
    print(f"  [strategies] {group[:28]:28} {name:28} best base={best:>7,} by {','.join(winners):12}"
          f" final={final:>7,} from {','.join(row['final_from'])}"
          f" gains " + " ".join(f"{k}={gains[k]:+d}" for k in IMPROVERS)
          + f" c6 |C|/L={row['c6_certified_ratio']:.4f}", flush=True)
    return row


def summarise(rows: list[dict]) -> dict:
    out = {}
    for g in sorted({r["group"] for r in rows}) + ["ALL"]:
        grows = rows if g == "ALL" else [r for r in rows if r["group"] == g]
        k = len(grows)
        per = {}
        for s in BASE:
            wins = sum(s in r["winners"] for r in grows)
            sole = sum(r["sole_winner"] == s for r in grows)
            per[s] = {"wins": wins, "sole_wins": sole, "win_rate": wins / k if k else 0.0}
        improvers = {}
        for s in IMPROVERS:
            imp = [r["gains"][s] for r in grows if r["gains"][s] > 0]
            improvers[s] = {"improved": len(imp), "improved_rate": len(imp) / k if k else 0.0,
                            "ties": sum(r["gains"][s] == 0 for r in grows),
                            "worse": sum(r["gains"][s] < 0 for r in grows),
                            "total_gain": sum(imp), "mean_gain_when_improved": sum(imp) / len(imp) if imp else 0.0}
        out[g] = {
            "instances": k,
            "per_strategy": per,
            "improvers": improvers,
            "final_source_counts": {s: sum(s in r["final_from"] for r in grows) for s in PRE_FINAL},
            "c5_search_gain": sum(r["c5_search_gain"] for r in grows),
            "c5_reduce_gain": sum(r["c5_reduce_gain"] for r in grows),
            "c6_mean_rounds": (sum(r["c6_rounds_run"] for r in grows) / k) if k else 0.0,
            "max_certified_ratio": max((r["c6_certified_ratio"] for r in grows), default=0.0),
        }
    return out


def print_table(summary: dict) -> None:
    header = f"{'family':44} {'inst':>5} " + " ".join(f"{s:>5}" for s in BASE)
    print("\nWins among the base candidates c0..c3 (ties credit every tied candidate; [sole wins] in the second line)")
    print(header)
    print("-" * len(header))
    for g, s in summary.items():
        per = s["per_strategy"]
        print(f"{g[:44]:44} {s['instances']:>5} " + " ".join(f"{per[k]['wins']:>5}" for k in BASE))
        print(f"{'':44} {'':>5} " + " ".join(f"{'[' + str(per[k]['sole_wins']) + ']':>5}" for k in BASE))
    print("\nImprovers: instances on which each one is strictly smaller than the best of the candidates"
          " before it [total vertices saved]")
    header = f"{'family':44} {'inst':>5} " + " ".join(f"{s:>12}" for s in IMPROVERS) + "  max|C|/L"
    print(header)
    print("-" * len(header))
    for g, s in summary.items():
        imp = s["improvers"]
        print(f"{g[:44]:44} {s['instances']:>5} "
              + " ".join(f"{imp[k]['improved']:>5} [{imp[k]['total_gain']:>4}]" for k in IMPROVERS)
              + f"  {s['max_certified_ratio']:>9.4f}")
    print(f"\nSource of the final cover {FINAL_NAME} (number of instances on which the refinement of"
          " each candidate attains its size; ties credit every source)")
    header2 = f"{'family':44} {'inst':>5} " + " ".join(f"{s:>5}" for s in PRE_FINAL)
    print(header2)
    print("-" * len(header2))
    for g, s in summary.items():
        src = s["final_source_counts"]
        print(f"{g[:44]:44} {s['instances']:>5} " + " ".join(f"{src[k]:>5}" for k in PRE_FINAL))
    print("\nLegend: " + "; ".join(f"{k} = {v}" for k, v in CANDIDATE_NAMES.items()))


def main() -> None:
    global REFINE_BUDGET, SEARCH_ROUNDS, SEARCH_BUDGET
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="smaller small-graph sweep")
    ap.add_argument("--skip-small", action="store_true", help="skip the small Part A graphs")
    ap.add_argument("--skip-large", action="store_true", help="skip the Part B families")
    ap.add_argument("--max-n", type=int, default=50_000, help="largest Part B instance (default 50000)")
    ap.add_argument("--dimacs", type=str, default=None, help="directory of edge-list files to include")
    ap.add_argument("--refine-budget", type=float, default=DEFAULT_REFINE_BUDGET,
                    help="work budget of the c7 refinement in units of (n + m) per cover "
                         f"(default {DEFAULT_REFINE_BUDGET}; -1 = unbounded)")
    ap.add_argument("--search-rounds", type=int, default=DEFAULT_SEARCH_ROUNDS,
                    help=f"c5: search + reduction rounds (default {DEFAULT_SEARCH_ROUNDS})")
    ap.add_argument("--search-budget", type=float, default=DEFAULT_SEARCH_BUDGET,
                    help=f"c5: local-search work per round in units of (n + m) (default {DEFAULT_SEARCH_BUDGET})")
    cc.add_timeout_argument(ap)
    args = ap.parse_args()
    REFINE_BUDGET = None if args.refine_budget < 0 else args.refine_budget
    SEARCH_ROUNDS = args.search_rounds
    SEARCH_BUDGET = args.search_budget

    started = time.time()
    rows: list[dict] = []
    if not args.skip_small:
        rng = random.Random(cc.SEED)
        for name, group, G in cc.small_instances(rng, big=not args.quick):
            rows.append(run_instance(name, group, G))
    limits = {"refine_budget": REFINE_BUDGET, "search_rounds": SEARCH_ROUNDS, "search_budget": SEARCH_BUDGET}
    skipped: list[str] = []
    with cc.InstanceRunner(args.timeout) as runner:
        if not args.skip_large:
            for name, group, _ in cc.large_instances(args.max_n):
                row = runner.run(_large_job, name, args.max_n, limits)
                if row is None:
                    print(f"  [strategies] {group[:28]:28} {name:28} skipped (more than {args.timeout:g} s)", flush=True)
                    skipped.append(name)
                else:
                    rows.append(row)
                gc.collect()
        if args.dimacs:
            for path in sorted(Path(args.dimacs).iterdir()):
                if path.is_file():
                    row = runner.run(_dimacs_job, str(path), limits)
                    if row is None:
                        print(f"  [strategies] {path.name}: skipped (more than {args.timeout:g} s)", flush=True)
                        skipped.append(path.name)
                    elif row:
                        rows.append(row)

    summary = summarise(rows)
    out = cc.OUT_DIR
    diag = ["c5_search_gain", "c5_reduce_gain", "c5_rounds_improved", "c6_rounds_run", "c6_forced",
            "c6_lower_bound", "c6_certified_ratio", "c0_gain", "two_minus_epsilon_certified", "epsilon_n", "ratio_bound_n", "elapsed_seconds"]
    with (out / "car_strategies.csv").open("w", encoding="utf-8") as fh:
        fh.write("group,name,n,m," + ",".join(CANDIDATE_NAMES) + ",best_base,winners,sole_winner,final_from,"
                 + ",".join(f"{k}_gain" for k in IMPROVERS) + "," + ",".join(diag) + "\n")
        for r in rows:
            fh.write(f"\"{r['group']}\",{r['name']},{r['n']},{r['m']},"
                     + ",".join(str(r["sizes"][k]) for k in CANDIDATE_NAMES)
                     + f",{r['best_base']},{'+'.join(r['winners'])},{r['sole_winner'] or ''},{'+'.join(r['final_from'])},"
                     + ",".join(str(r["gains"][k]) for k in IMPROVERS) + ","
                     + ",".join(f"{r[k]:.6f}" if isinstance(r[k], float) else str(r[k]) for k in diag) + "\n")
    with (out / "car_strategies_summary.csv").open("w", encoding="utf-8") as fh:
        fh.write("group,instances,strategy,name,wins_or_improved,sole_wins,rate,total_gain,final_source\n")
        for g, s in summary.items():
            src = s["final_source_counts"]
            for k in BASE:
                p = s["per_strategy"][k]
                fh.write(f"\"{g}\",{s['instances']},{k},\"{CANDIDATE_NAMES[k]}\","
                         f"{p['wins']},{p['sole_wins']},{p['win_rate']:.4f},,{src[k]}\n")
            for k in IMPROVERS:
                p = s["improvers"][k]
                fh.write(f"\"{g}\",{s['instances']},{k},\"{CANDIDATE_NAMES[k]} (strict improvements over "
                         f"c0..c{int(k[1:]) - 1})\",{p['improved']},,{p['improved_rate']:.4f},{p['total_gain']},"
                         f"{src.get(k, '')}\n")
    (out / "car_strategies.json").write_text(json.dumps(
        {"environment": cc.environment(),
         "candidates": CANDIDATE_NAMES, "base_strategies": BASE,
         "refine_budget": REFINE_BUDGET, "search_rounds": SEARCH_ROUNDS, "search_budget": SEARCH_BUDGET,
         "timeout": args.timeout, "skipped_instances": skipped,
         "summary": summary, "rows": rows,
         "elapsed_seconds": time.time() - started}, indent=2, default=str), encoding="utf-8")
    print_table(summary)
    if skipped:
        print(f"\nSkipped (more than {args.timeout:g} s): {', '.join(skipped)}")


if __name__ == "__main__":
    main()
