"""Near-bipartite CAR study for the repository Varela implementation.

A graph on n vertices is (1/2 - eps)-almost bipartite when it has two disjoint
independent sets A and B with at least (1/2 - eps) n vertices each. Assuming the
Unique Games Conjecture it is NP-hard, on such graphs, to find an independent
set with delta n vertices, for arbitrarily small constants eps, delta > 0
(Bansal and Khot, FOCS 2009).

Every instance is built with planted sets A and B, and X = V - (A + B). The
driver runs ``varela.algorithm.find_vertex_cover`` (strategy c9 + improver chain)
and checks structural inequalities and predictions that no longer depend on the
former 2-MINSAT pipeline:

Proved / structural (a violation is an error of the driver or of the implementation):

  T1  C is a vertex cover of G;
  T2  every vertex of C has a neighbour outside C (minimal cover after pruning);
  T3  tau(G) <= n - max(|A|, |B|).

Predictions (confirmed or refuted by the run):

  P3  cover:     |C| <= min(|A|, |B|) + 2 |X|;
  P4  fraction:  |C| <= 3 n / 4   when eps <= 0.05;
  P5  bipartite: on components that are bipartite after removing X, the cover is
                 no larger than |X| + tau(G - X) upper-bounded via matching.

Run from the repository root:

    python car/car_near_bipartite.py --medium --max-n 200
"""

from __future__ import annotations

import argparse
import json
import random
import time

import networkx as nx

import car_common as cc
from car_common import FINAL_NAME, final_candidates

SEED = 20261217
FRACTION_EPS = 0.05
FRACTION_BOUND = 0.75
PREDICTIONS = ("P3_cover", "P4_fraction")
THEOREMS = ("T1_cover", "T2_minimal", "T3_tau")


def _split(n: int, eps: float) -> tuple[list, list, list]:
    x = max(1, round(2 * eps * n))
    if (n - x) % 2:
        x += 1
    half = (n - x) // 2
    return list(range(half)), list(range(half, 2 * half)), list(range(2 * half, n))


def planted(n: int, eps: float, degree: float, rng: random.Random, *, dense: float = 0.0,
            x_mode: str = "random") -> tuple[nx.Graph, list, list]:
    A, B, X = _split(n, eps)
    G = nx.Graph()
    G.add_nodes_from(range(n))
    p_ab = dense if dense else min(1.0, degree / max(1, len(B)))
    p_x = dense if dense else min(1.0, degree / n)
    for a in A:
        for b in B:
            if rng.random() < p_ab:
                G.add_edge(a, b)
    others = A + B
    for i, x in enumerate(X):
        if x_mode == "complete":
            G.add_edges_from((x, w) for w in others)
            continue
        for w in others:
            if rng.random() < p_x:
                G.add_edge(x, w)
        for y in X[i + 1:]:
            if x_mode == "clique" or rng.random() < p_x:
                G.add_edge(x, y)
    return G, A, B


def odd_cycle_blowup(k: int, t: int) -> tuple[nx.Graph, list, list]:
    classes = [list(range(c * t, (c + 1) * t)) for c in range(2 * k + 1)]
    G = nx.Graph()
    for c in range(2 * k + 1):
        nxt = classes[(c + 1) % (2 * k + 1)]
        G.add_edges_from((u, v) for u in classes[c] for v in nxt)
    A = [v for c in range(0, 2 * k, 2) for v in classes[c]]
    B = [v for c in range(1, 2 * k, 2) for v in classes[c]]
    return G, A, B


def bipartite_plus_noise(n: int, eps: float, degree: float, rng: random.Random) -> tuple[nx.Graph, list, list]:
    half = n // 2
    left, right = list(range(half)), list(range(half, 2 * half))
    G = nx.Graph()
    G.add_nodes_from(range(2 * half))
    p = min(1.0, degree / half)
    for a in left:
        for b in right:
            if rng.random() < p:
                G.add_edge(a, b)
    removed: set = set()
    for _ in range(max(1, round(2 * eps * n))):
        side = left if rng.random() < 0.5 else right
        u, v = rng.sample(side, 2)
        G.add_edge(u, v)
        if u not in removed and v not in removed:
            removed.add(u)
    return G, [v for v in left if v not in removed], [v for v in right if v not in removed]


def double_stars(n: int, eps: float, leaves: int, rng: random.Random) -> tuple[nx.Graph, list, list]:
    x = max(1, round(2 * eps * n))
    size = 2 * leaves + 2
    copies = max(1, (n - x) // size)
    G = nx.Graph()
    A, B = [], []
    for c in range(copies):
        base = c * size
        c1, c2 = base, base + 1
        l1 = list(range(base + 2, base + 2 + leaves))
        l2 = list(range(base + 2 + leaves, base + size))
        G.add_edge(c1, c2)
        G.add_edges_from((c1, v) for v in l1)
        G.add_edges_from((c2, v) for v in l2)
        A += [c1] + l2
        B += [c2] + l1
    core = list(G.nodes())
    for i in range(x):
        v = copies * size + i
        G.add_edges_from((v, w) for w in rng.sample(core, min(3, len(core))))
    return G, A, B


def instances(max_n: int, quick: bool, medium: bool):
    sizes = (60, 120) if quick else ((50, 100, 200) if medium else (100, 200, 500, 1000))
    epsilons = (0.02, 0.05) if quick else (0.01, 0.02, 0.05, 0.1)
    for n in (s for s in sizes if s <= max_n):
        for eps in epsilons:
            tag = f"n{n}_eps{eps:g}"
            for d in (3, 6):
                yield (f"planted_d{d}_{tag}", f"planted sparse, degree {d}",
                       lambda rng, n=n, eps=eps, d=d: planted(n, eps, d, rng))
            yield (f"planted_dense_{tag}", "planted dense, p = 0.25",
                   lambda rng, n=n, eps=eps: planted(n, eps, 0, rng, dense=0.25))
            yield (f"x_clique_{tag}", "X is a clique, degree 6",
                   lambda rng, n=n, eps=eps: planted(n, eps, 6, rng, x_mode="clique"))
            yield (f"x_complete_{tag}", "X joined to A and B, degree 3",
                   lambda rng, n=n, eps=eps: planted(n, eps, 3, rng, x_mode="complete"))
            yield (f"noise_{tag}", "bipartite plus edges inside the sides, degree 6",
                   lambda rng, n=n, eps=eps: bipartite_plus_noise(n, eps, 6, rng))
            yield (f"double_stars_{tag}", "disjoint double stars with a bridge plus X",
                   lambda rng, n=n, eps=eps: double_stars(n, eps, 5, rng))
        for k in (2, 5, 10):
            t = n // (2 * k + 1)
            if t >= 1:
                yield (f"odd_cycle_blowup_k{k}_t{t}", "odd cycle blow-up",
                       lambda rng, k=k, t=t: odd_cycle_blowup(k, t))


def _is_minimal_cover(graph: nx.Graph, cover: set) -> bool:
    for v in cover:
        if all(w in cover for w in graph[v]):
            return False
    return True


def evaluate(name: str, group: str, graph: nx.Graph, A: list, B: list, exact_max_n: int) -> dict:
    graph = nx.Graph(graph)
    graph.remove_edges_from(list(nx.selfloop_edges(graph)))
    graph.remove_nodes_from(list(nx.isolates(graph)))
    vertices = set(graph.nodes())
    A, B = set(A) & vertices, set(B) & vertices
    for side, label in ((A, "A"), (B, "B")):
        if any(graph.has_edge(u, v) for u in side for v in graph[u] if v in side):
            raise AssertionError(f"{name}: planted set {label} is not independent")
    X = vertices - A - B
    n, m = graph.number_of_nodes(), graph.number_of_edges()
    e_x = sum(1 for u, v in graph.edges() if u in X or v in X)
    eps = 0.5 - min(len(A), len(B)) / n

    started = time.perf_counter()
    cover = set(final_candidates(graph)[FINAL_NAME])
    elapsed = time.perf_counter() - started

    is_cover = all(u in cover or v in cover for u, v in graph.edges())
    if not is_cover:
        raise AssertionError(f"{name}: the output is not a vertex cover")

    tau_upper = n - max(len(A), len(B))
    lower, lower_method, _ = cc.best_lower_bound(graph)
    tau = None
    if n <= exact_max_n:
        tau, _ = cc.exact_vertex_cover_size(graph)
        lower = tau
    size = len(cover)

    theorems = {
        "T1_cover": is_cover,
        "T2_minimal": _is_minimal_cover(graph, cover),
        "T3_tau": (tau if tau is not None else lower) <= tau_upper,
    }
    predictions = {
        "P3_cover": size <= min(len(A), len(B)) + 2 * len(X),
        "P4_fraction": None if eps > FRACTION_EPS else size <= FRACTION_BOUND * n,
    }
    row = {
        "group": group, "name": name, "n": n, "m": m,
        "size_A": len(A), "size_B": len(B), "size_X": len(X), "eps": eps,
        "edges_at_X": e_x,
        "cover": size, "cover_fraction": size / n, "independent_fraction": 1.0 - size / n,
        "cover_bound_P3": min(len(A), len(B)) + 2 * len(X),
        "tau": tau, "tau_upper": tau_upper, "lower_bound": lower, "lower_bound_method": lower_method,
        "ratio": None if tau is None else size / tau,
        "ratio_upper_bound": size / lower if lower else None,
        "theorems": theorems, "predictions": predictions,
        "elapsed_seconds": elapsed,
    }
    marks = "".join("-" if predictions[p] is None else ("Y" if predictions[p] else "N") for p in PREDICTIONS)
    ratio_s = f"{row['ratio_upper_bound']:.3f}" if row["ratio_upper_bound"] is not None else "na"
    print(f"  [near-bipartite] {name:34} n={n:>4} m={m:>6} eps={eps:.3f} "
          f"|C|/n={size / n:.3f} ratio<={ratio_s} P3-P4={marks} {elapsed:6.2f}s",
          flush=True)
    return row


def _instance_job(name: str, max_n: int, quick: bool, medium: bool, exact_max_n: int) -> dict:
    for candidate, group, build in instances(max_n, quick, medium):
        if candidate == name:
            graph, A, B = build(cc.instance_rng(SEED, name))
            return evaluate(candidate, group, graph, A, B, exact_max_n)
    raise KeyError(name)


def summarise(rows: list[dict]) -> dict:
    result = {}
    for group in sorted({row["group"] for row in rows}) + ["ALL"]:
        selected = rows if group == "ALL" else [row for row in rows if row["group"] == group]
        if not selected:
            continue
        entry = {
            "instances": len(selected),
            "max_cover_fraction": max(row["cover_fraction"] for row in selected),
            "mean_cover_fraction": sum(row["cover_fraction"] for row in selected) / len(selected),
            "min_independent_fraction": min(row["independent_fraction"] for row in selected),
            "max_ratio_upper_bound": max((row["ratio_upper_bound"] for row in selected
                                          if row["ratio_upper_bound"] is not None), default=None),
            "max_exact_ratio": max((row["ratio"] for row in selected if row["ratio"] is not None), default=None),
            "seconds": sum(row["elapsed_seconds"] for row in selected),
        }
        for key in THEOREMS:
            entry[f"{key}_violations"] = sum(not row["theorems"][key] for row in selected)
        for key in PREDICTIONS:
            tested = [row["predictions"][key] for row in selected if row["predictions"][key] is not None]
            entry[f"{key}_tested"] = len(tested)
            entry[f"{key}_held"] = sum(1 for t in tested if t)
        result[group] = entry
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--quick", action="store_true")
    profile.add_argument("--medium", action="store_true")
    parser.add_argument("--max-n", type=int, default=1000)
    parser.add_argument("--exact-max-n", type=int, default=60,
                        help="compute the exact optimum up to this many vertices (default 60)")
    cc.add_timeout_argument(parser)
    args = parser.parse_args()

    names = [name for name, _, _ in instances(args.max_n, args.quick, args.medium)]
    rows: list[dict] = []
    skipped: list[str] = []
    started = time.time()
    with cc.InstanceRunner(args.timeout) as runner:
        for name in names:
            row = runner.run(_instance_job, name, args.max_n, args.quick, args.medium, args.exact_max_n)
            if row is None:
                skipped.append(name)
            else:
                rows.append(row)

    summary = summarise(rows)
    output = cc.OUT_DIR
    columns = ["group", "name", "n", "m", "size_A", "size_B", "size_X", "eps", "edges_at_X",
               "cover", "cover_fraction", "independent_fraction", "cover_bound_P3", "tau", "tau_upper",
               "lower_bound", "ratio", "ratio_upper_bound", "elapsed_seconds"]
    with (output / "car_near_bipartite.csv").open("w", encoding="utf-8") as handle:
        handle.write(",".join(columns + list(THEOREMS) + list(PREDICTIONS)) + "\n")
        for row in rows:
            values = [row[key] for key in columns]
            values += [row["theorems"][key] for key in THEOREMS]
            values += [row["predictions"][key] for key in PREDICTIONS]
            handle.write(",".join(f'"{value}"' if isinstance(value, str) else ("" if value is None else str(value))
                                  for value in values) + "\n")
    with (output / "car_near_bipartite_summary.csv").open("w", encoding="utf-8") as handle:
        keys = list(next(iter(summary.values()))) if summary else []
        handle.write(",".join(["group", *keys]) + "\n")
        for group, entry in summary.items():
            handle.write(",".join([f'"{group}"', *("" if entry[key] is None else str(entry[key]) for key in keys)]) + "\n")
    (output / "car_near_bipartite.json").write_text(json.dumps({
        "varela_version": cc.__version__,
        "environment": cc.environment(),
        "seed": SEED,
        "max_n": args.max_n,
        "fraction_eps": FRACTION_EPS,
        "fraction_bound": FRACTION_BOUND,
        "skipped_instances": skipped,
        "summary": summary,
        "rows": rows,
        "elapsed_seconds": time.time() - started,
    }, indent=2), encoding="utf-8")
    print(json.dumps(summary.get("ALL", {}), indent=2))


if __name__ == "__main__":
    main()
