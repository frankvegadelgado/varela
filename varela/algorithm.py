# Created on 26/07/2025
# Author: Frank Vega
"""Varela: improved bipartite layers with a pruned matching candidate."""

from __future__ import annotations

import itertools
from collections.abc import Iterable, Mapping
from typing import Any

import networkx as nx

from . import bipartite_peel
from . import consensus_force
from . import local_search
from . import reduce_search
from . import subdivision_reduction
from . import utils

# Defaults of strategy c9
DEFAULT_LAYER_PHASES = bipartite_peel.DEFAULT_PHASES
DEFAULT_LAYER_ORDERS = bipartite_peel.DEFAULT_MAX_ORDERS


def _prune_adj(adj: Mapping[Any, Iterable[Any]], cover: set[Any]) -> set[Any]:
    """Drop cover vertices whose neighbours are all in the cover (one pass)."""
    out = set(cover)
    for v in list(out):
        if v in adj and all(w in out for w in adj[v]):
            out.discard(v)
    return out


def _remove_redundant(graph: nx.Graph, cover: set[Any]) -> set[Any]:
    """Remove, in increasing degree order, every vertex whose neighbours are all in the cover."""
    cover = set(cover)
    for v in sorted(cover, key=lambda x: graph.degree(x)):
        if all(w in cover for w in graph[v]):
            cover.discard(v)
    return cover


def _matching_endpoints(matching: Iterable[tuple[Any, Any]]) -> set[Any]:
    return {vertex for edge in matching for vertex in edge}


def _consensus_inner(adj: dict[Any, set[Any]]) -> set[Any]:
    """Residual solver for consensus forcing: best of matching cover and subdivision reduction."""
    if not adj:
        return set()
    residual = nx.Graph()
    residual.add_edges_from((u, v) for u, nb in adj.items() for v in nb if v != u)
    matching = nx.approximation.min_maximal_matching(residual)
    matched = _prune_adj(adj, _matching_endpoints(matching))
    reduced = _prune_adj(
        adj,
        subdivision_reduction.subdivision_vertex_cover(adj, None, "max", True),
    )
    return matched if len(matched) <= len(reduced) else reduced


def c9_cover(
    graph: nx.Graph,
    phases: int = DEFAULT_LAYER_PHASES,
    max_orders: int = DEFAULT_LAYER_ORDERS,
    info: dict | None = None,
) -> set[Any]:
    """Strategy c9: bipartite layers (see :mod:`varela.bipartite_peel`), pruned."""
    adj = {v: set(graph[v]) - {v} for v in graph}
    cover = bipartite_peel.bipartite_layers_cover(
        adj, phases=phases, max_orders=max_orders, info=info
    )
    return _remove_redundant(graph, cover)


def _improve(graph: nx.Graph, cover: set[Any]) -> set[Any]:
    """
    Improver chain after Salvador (c14--c16): never returns a larger cover.

    Order: (1,2)-swap local search, reduce-and-search, consensus forcing; then prune.
    """
    adjacency = {v: set(graph[v]) - {v} for v in graph}
    current = set(cover)

    searched = local_search.improve_vertex_cover(adjacency, current)
    if len(searched) <= len(current) and utils.is_vertex_cover(graph, searched):
        current = set(searched)

    reduced = set(reduce_search.reduce_search_cover(adjacency, current))
    if len(reduced) <= len(current) and utils.is_vertex_cover(graph, reduced):
        current = reduced

    pool = [set(cover), set(current)]
    forced = consensus_force.consensus_force_cover(
        adjacency, pool, _consensus_inner, _prune_adj
    )
    if len(forced) <= len(current) and utils.is_vertex_cover(graph, forced):
        current = set(forced)

    return _remove_redundant(graph, current)


def find_vertex_cover(graph: nx.Graph, *, info: dict[str, int | bool] | None = None) -> set[Any]:
    """
    Keep the smaller of the improved c9 cover and the pruned maximal-matching cover.

    Args:
        graph: Input undirected NetworkX graph.
        info: Optional dictionary populated with matching_size, matching_cover_size,
            r (components with an edge), z (those that retain every matching
            endpoint after pruning), lower_bound (matching_size + z), and
            ratio_certified (whether the lower bound certifies factor 1.999999999).
            All counts refer to the graph after removing loops and isolates.

    Returns:
        A set of vertices forming an approximate vertex cover (empty if no edges).

    Raises:
        ValueError: If input is not an undirected NetworkX graph.
    """
    if not isinstance(graph, nx.Graph) or graph.is_directed():
        raise ValueError("Input must be an undirected NetworkX Graph.")

    working = graph.copy() if graph.number_of_edges() else nx.Graph()
    working.remove_edges_from(list(nx.selfloop_edges(working)))
    working.remove_nodes_from(list(nx.isolates(working)))

    improved = _improve(working, c9_cover(working)) if working else set()
    # Parallel edges impose the same cover constraint as a single edge.
    matching_graph = nx.Graph(working) if working.is_multigraph() else working
    matching = nx.approximation.min_maximal_matching(matching_graph)
    endpoints = _matching_endpoints(matching)
    matched = _prune_adj(matching_graph.adj, endpoints)
    cover = min(improved, matched, key=len)

    if info is not None:
        removed = endpoints - matched
        r = z = 0
        for component in nx.connected_components(matching_graph):
            r += 1
            z += removed.isdisjoint(component)
        lower_bound = len(matching) + z
        info.update(
            matching_size=len(matching),
            matching_cover_size=len(matched),
            r=r,
            z=z,
            lower_bound=lower_bound,
            ratio_certified=1_000_000_000 * len(cover) <= 1_999_999_999 * lower_bound,
        )
    return cover


def find_vertex_cover_brute_force(graph: nx.Graph):
    """Exact minimum vertex cover in exponential time (for small graphs / testing)."""
    if graph.number_of_nodes() == 0 or graph.number_of_edges() == 0:
        return None

    working = graph.copy()
    working.remove_edges_from(list(nx.selfloop_edges(working)))
    working.remove_nodes_from(list(nx.isolates(working)))

    if working.number_of_nodes() == 0:
        return set()

    n = working.number_of_nodes()
    for k in range(1, n + 1):
        for candidate in itertools.combinations(working.nodes(), k):
            cover = set(candidate)
            if utils.is_vertex_cover(working, cover):
                return cover
    return None


def find_vertex_cover_approximation(graph: nx.Graph):
    """2-approximation via NetworkX min weighted vertex cover (comparison baseline)."""
    if graph.number_of_nodes() == 0 or graph.number_of_edges() == 0:
        return None
    return nx.approximation.vertex_cover.min_weighted_vertex_cover(graph)
