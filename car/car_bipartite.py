"""Bipartite CAR study for the repository Varela implementation.

All instances have a known optimum by Konig's theorem.  The medium profile is
bounded by ``--max-n`` (200 from ``run_all.py``) and includes sparse and dense
families.  This driver records both the exact ratio and Varela's executable
``2 - epsilon`` diagnostics based on improvement over its c0 baseline.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

import networkx as nx

import car_common as cc
from varela.algorithm import CANDIDATE_NAMES, FINAL_NAME, final_candidates

SEED = 20260311
NAMES = list(CANDIDATE_NAMES)


def crown(half: int) -> nx.Graph:
    graph = nx.complete_bipartite_graph(half, half)
    graph.remove_edges_from((i, half + i) for i in range(half))
    return graph


def instances(max_n: int, quick: bool, medium: bool, rng: random.Random):
    requested = (50, 100) if quick else ((50, 100, 200) if medium else (50, 100, 200, 500, 1000))
    for n in (size for size in requested if size <= max_n):
        yield f"path_{n}", "paths", lambda n=n: nx.path_graph(n)
        even_n = n - n % 2
        yield f"cycle_{even_n}", "even cycles", lambda n=even_n: nx.cycle_graph(n)
        rows = max(2, int(n ** 0.5))
        cols = max(2, n // rows)
        if rows * cols <= max_n:
            yield f"grid_{rows}x{cols}", "grids", lambda r=rows, c=cols: nx.grid_2d_graph(r, c)
        half = n // 2
        yield f"complete_bipartite_{half}", "complete bipartite", lambda h=half: nx.complete_bipartite_graph(h, h)
        yield f"crown_{half}", "crown graphs", lambda h=half: crown(h)
        reps = 1 if medium else 2
        for rep in range(reps):
            sparse_seed = rng.randrange(2**32)
            dense_seed = rng.randrange(2**32)
            yield f"random_sparse_{n}_{rep}", "random sparse bipartite", (
                lambda n=n, s=sparse_seed: nx.bipartite.random_graph(n // 2, n - n // 2, min(1.0, 6 / n), seed=s)
            )
            if n <= 100:
                yield f"random_dense_{n}_{rep}", "random dense bipartite", (
                    lambda n=n, s=dense_seed: nx.bipartite.random_graph(n // 2, n - n // 2, 0.25, seed=s)
                )
    for dimension in range(3, 12):
        if 2**dimension <= max_n:
            yield f"hypercube_{dimension}", "hypercubes", lambda d=dimension: nx.hypercube_graph(d)


def exact_tau(graph: nx.Graph) -> int:
    if graph.number_of_edges() == 0:
        return 0
    colors = nx.bipartite.color(graph)
    left = {vertex for vertex, color in colors.items() if color == 0}
    matching = nx.algorithms.bipartite.maximum_matching(graph, top_nodes=left)
    return len(matching) // 2


def evaluate(name: str, group: str, graph: nx.Graph) -> dict:
    graph = nx.Graph(graph)
    graph.remove_edges_from(nx.selfloop_edges(graph))
    graph.remove_nodes_from(list(nx.isolates(graph)))
    started = time.perf_counter()
    info: dict = {}
    candidates = final_candidates(graph, info=info)
    elapsed = time.perf_counter() - started
    sizes = {key: len(candidates[key]) for key in NAMES}
    tau = exact_tau(graph)
    final = sizes[FINAL_NAME]
    for key in NAMES:
        cover = candidates[key]
        if not all(u in cover or v in cover for u, v in graph.edges()):
            raise AssertionError(f"{name}: {key} is not a vertex cover")
        if len(cover) < tau:
            raise AssertionError(f"{name}: {key} is smaller than the exact optimum")
    row = {
        "group": group,
        "name": name,
        "n": graph.number_of_nodes(),
        "m": graph.number_of_edges(),
        "tau": tau,
        "sizes": sizes,
        "final": final,
        "ratio": final / tau if tau else 1.0,
        "optimal": final == tau,
        "c0_gain": info.get("improvement_over_c0", 0),
        "two_minus_epsilon_certified": info.get("two_minus_epsilon_certified", False),
        "epsilon_n": info.get("epsilon_n", 0.0),
        "ratio_bound_n": info.get("ratio_bound_n", 2.0),
        "lower_bound": info.get("c6_lower_bound", tau),
        "ratio_upper_bound": final / info["c6_lower_bound"] if info.get("c6_lower_bound") else 1.0,
        "elapsed_seconds": elapsed,
    }
    print(f"  [bipartite] {group[:26]:26} {name:30} n={row['n']:>4} m={row['m']:>6} "
          f"tau={tau:>4} final={final:>4} ratio={row['ratio']:.4f} gain={row['c0_gain']:>3} "
          f"{elapsed:6.2f}s", flush=True)
    return row


def _instance_job(name: str, max_n: int, quick: bool, medium: bool) -> dict:
    for candidate_name, group, build in instances(max_n, quick, medium, random.Random(SEED)):
        if candidate_name == name:
            return evaluate(candidate_name, group, build())
    raise KeyError(name)


def summarise(rows: list[dict]) -> dict:
    result = {}
    groups = sorted({row["group"] for row in rows}) + ["ALL"]
    for group in groups:
        selected = rows if group == "ALL" else [row for row in rows if row["group"] == group]
        if not selected:
            continue
        result[group] = {
            "instances": len(selected),
            "optimal": sum(row["optimal"] for row in selected),
            "max_ratio": max(row["ratio"] for row in selected),
            "certified_two_minus_epsilon": sum(row["two_minus_epsilon_certified"] for row in selected),
            "max_ratio_bound_n": max(row["ratio_bound_n"] for row in selected),
            "total_c0_gain": sum(row["c0_gain"] for row in selected),
            "seconds": sum(row["elapsed_seconds"] for row in selected),
        }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--quick", action="store_true")
    profile.add_argument("--medium", action="store_true")
    parser.add_argument("--max-n", type=int, default=1000)
    cc.add_timeout_argument(parser)
    args = parser.parse_args()

    names = [(name, group) for name, group, _ in instances(args.max_n, args.quick, args.medium, random.Random(SEED))]
    rows: list[dict] = []
    skipped: list[str] = []
    started = time.time()
    with cc.InstanceRunner(args.timeout) as runner:
        for name, _ in names:
            row = runner.run(_instance_job, name, args.max_n, args.quick, args.medium)
            if row is None:
                skipped.append(name)
            else:
                rows.append(row)

    summary = summarise(rows)
    output = cc.OUT_DIR
    with (output / "car_bipartite.csv").open("w", encoding="utf-8") as handle:
        columns = ["group", "name", "n", "m", "tau", *NAMES, "final", "ratio", "optimal", "c0_gain",
                   "two_minus_epsilon_certified", "epsilon_n", "ratio_bound_n", "lower_bound",
                   "ratio_upper_bound", "elapsed_seconds"]
        handle.write(",".join(columns) + "\n")
        for row in rows:
            values = [row["group"], row["name"], row["n"], row["m"], row["tau"],
                      *(row["sizes"][key] for key in NAMES), row["final"], row["ratio"], row["optimal"],
                      row["c0_gain"], row["two_minus_epsilon_certified"], row["epsilon_n"],
                      row["ratio_bound_n"], row["lower_bound"], row["ratio_upper_bound"], row["elapsed_seconds"]]
            handle.write(",".join(f'"{value}"' if isinstance(value, str) else str(value) for value in values) + "\n")
    (output / "car_bipartite.json").write_text(json.dumps({
        "varela_version": cc.__version__,
        "environment": cc.environment(),
        "seed": SEED,
        "max_n": args.max_n,
        "skipped_instances": skipped,
        "summary": summary,
        "rows": rows,
        "elapsed_seconds": time.time() - started,
    }, indent=2), encoding="utf-8")
    print(json.dumps(summary.get("ALL", {}), indent=2))


if __name__ == "__main__":
    main()