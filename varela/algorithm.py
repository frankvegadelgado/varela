# Created on 26/07/2025
# Author: Frank Vega

import heapq
import itertools
import math

import networkx as nx
import numpy as np

from . import utils

# Number of random hyperplanes tried when rounding the SDP solution.
ROUNDING_TRIALS = 100
# Limits of the low-rank SDP solver (coordinate sweeps and relative progress).
SDP_MAX_SWEEPS = 500
SDP_TOLERANCE = 1e-7
# Seed of the pseudo-random generator, fixed so that covers are reproducible.
SEED = 0


def _solve_sdp(n, indptr, indices, rng):
    """
    Solve the semidefinite relaxation of the 2-MINSAT instance of the graph.

    The instance has a variable x_u per vertex and, per edge (u, v), the clauses
    (not x_u or x_v) and (not x_v or x_u). In the relaxation of Avidor and Zwick
    (unit vectors v_0, v_1, ..., v_n; a literal x_u is the vector v_u and its
    negation is -v_u) the two clauses of an edge contribute

        (3 - v_0.v_u + v_0.v_v + v_u.v_v)/4 + (3 + v_0.v_u - v_0.v_v + v_u.v_v)/4
            = (3 + v_u.v_v)/2,

    so the objective does not depend on v_0, and v_0 orthogonal to every v_u
    satisfies all the triangle constraints that involve v_0. The relaxation is
    therefore

        minimize   sum over edges (u, v) of (3 + v_u.v_v)/2
        subject to |v_u| = 1 for every vertex u,

    which is solved here in its low-rank form (rank k > sqrt(2n)) by cyclic
    coordinate descent: v_u <- -normalize(sum of v_w over the neighbours w of u).

    Args:
        n: Number of vertices.
        indptr, indices: CSR adjacency structure of the graph.
        rng: numpy random generator.

    Returns:
        numpy array of shape (n, k) whose rows are the unit vectors v_u.
    """
    k = min(n, int(math.ceil(math.sqrt(2.0 * n))) + 1)
    vectors = rng.standard_normal((n, k))
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)

    m = len(indices) // 2
    threshold = SDP_TOLERANCE * max(1, m)
    for _ in range(SDP_MAX_SWEEPS):
        decrease = 0.0
        for u in range(n):
            g = vectors[indices[indptr[u]:indptr[u + 1]]].sum(axis=0)
            norm = float(np.linalg.norm(g))
            if norm > 1e-12:
                # Objective change of this update: (-norm) - g.v_u <= 0.
                decrease += norm + float(g @ vectors[u])
                vectors[u] = g / -norm
        if decrease <= threshold:
            break
    return vectors


def _round_sdp(vectors, edge_u, edge_v, rng):
    """
    Random hyperplane rounding of the SDP solution.

    x_u is set to true when v_u lies on the non-negative side of a random
    hyperplane. Among ROUNDING_TRIALS hyperplanes, the assignment satisfying the
    fewest clauses is returned (an edge satisfies 2 clauses when x_u = x_v and
    1 clause otherwise).

    Returns:
        Boolean numpy array: the truth value of x_u for every vertex index u.
    """
    n, k = vectors.shape
    best_assignment = None
    best_satisfied = None
    chunk = 16
    for start in range(0, ROUNDING_TRIALS, chunk):
        count = min(chunk, ROUNDING_TRIALS - start)
        normals = rng.standard_normal((k, count))
        sides = (vectors @ normals) >= 0.0
        equal = (sides[edge_u] == sides[edge_v]).sum(axis=0)
        satisfied = len(edge_u) + equal
        j = int(np.argmin(satisfied))
        if best_satisfied is None or satisfied[j] < best_satisfied:
            best_satisfied = int(satisfied[j])
            best_assignment = sides[:, j].copy()
    return best_assignment


def _bipartite_cover(graph):
    """Exact minimum vertex cover of a connected bipartite graph (Koenig's theorem)."""
    top, _ = nx.bipartite.sets(graph)
    matching = nx.bipartite.hopcroft_karp_matching(graph, top_nodes=top)
    return set(nx.bipartite.to_vertex_cover(graph, matching, top_nodes=top))


def _half_integral_reduction(graph):
    """
    Nemhauser-Trotter reduction through the bipartite double cover.

    Returns:
        (ones, halves): the vertices with value 1 and with value 1/2 in an optimal
        half-integral solution of the vertex cover linear program. Some minimum
        vertex cover of the graph contains every vertex of ``ones`` and is contained
        in the union of ``ones`` and ``halves``.
    """
    double = nx.Graph()
    left = [(v, 0) for v in graph.nodes()]
    double.add_nodes_from(left)
    double.add_nodes_from((v, 1) for v in graph.nodes())
    for u, v in graph.edges():
        double.add_edge((u, 0), (v, 1))
        double.add_edge((v, 0), (u, 1))
    matching = nx.bipartite.hopcroft_karp_matching(double, top_nodes=left)
    cover = nx.bipartite.to_vertex_cover(double, matching, top_nodes=left)
    ones, halves = set(), set()
    for v in graph.nodes():
        copies = ((v, 0) in cover) + ((v, 1) in cover)
        if copies == 2:
            ones.add(v)
        elif copies == 1:
            halves.add(v)
    return ones, halves


def _greedy_degree_cover(graph):
    """Vertex cover that repeatedly takes a vertex of maximum remaining degree."""
    degree = dict(graph.degree())
    heap = [(-d, i, v) for i, (v, d) in enumerate(degree.items()) if d > 0]
    order = {v: i for _, i, v in heap}
    heapq.heapify(heap)
    cover = set()
    while heap:
        d, _, v = heapq.heappop(heap)
        if v in cover or -d != degree[v] or degree[v] == 0:
            continue
        cover.add(v)
        for w in graph[v]:
            if w not in cover and degree[w] > 0:
                degree[w] -= 1
                if degree[w] > 0:
                    heapq.heappush(heap, (-degree[w], order[w], w))
        degree[v] = 0
    return cover


def _matching_cover(graph):
    """Vertex cover made of both endpoints of a maximal matching."""
    cover = set()
    for u, v in nx.approximation.min_maximal_matching(graph):
        cover.add(u)
        cover.add(v)
    return cover


def _repair_cover(graph):
    """
    Polynomial-time vertex cover of the subgraph of uncovered edges.

    Every connected component is treated on its own:
      * a bipartite component is covered exactly (Hopcroft-Karp and Koenig);
      * otherwise the Nemhauser-Trotter reduction fixes the vertices of value 1,
        discards the vertices of value 0, and the remaining kernel is covered,
        component by component, exactly when bipartite and otherwise by the
        smaller of the maximum-degree greedy cover and the maximal-matching cover.

    Args:
        graph: NetworkX graph whose edges are the uncovered edges.

    Returns:
        A set of vertices covering every edge of ``graph``.
    """
    cover = set()
    for component in nx.connected_components(graph):
        if len(component) < 2:
            continue
        sub = graph.subgraph(component)
        if nx.is_bipartite(sub):
            cover |= _bipartite_cover(sub)
            continue
        ones, halves = _half_integral_reduction(sub)
        cover |= ones
        kernel = sub.subgraph(halves)
        for part in nx.connected_components(kernel):
            if len(part) < 2:
                continue
            piece = kernel.subgraph(part)
            if nx.is_bipartite(piece):
                cover |= _bipartite_cover(piece)
            else:
                greedy = _greedy_degree_cover(piece)
                matched = _matching_cover(piece)
                cover |= greedy if len(greedy) <= len(matched) else matched
    return cover


def _remove_redundant(graph, cover):
    """Remove, in increasing degree order, every vertex whose neighbours are all in the cover."""
    for v in sorted(cover, key=lambda x: graph.degree(x)):
        if all(w in cover for w in graph[v]):
            cover.remove(v)
    return cover


def vertex_cover_minsat(working_graph):
    """
    Approximate vertex cover through 2-MINSAT.

    A variable x_u is created for each vertex u and, for each edge (u, v), the
    clauses (not x_u or x_v) and (not x_v or x_u). The conjunction of these clauses
    is given to the semidefinite programming relaxation and randomized rounding
    for 2-MINSAT of Avidor and Zwick, and S is the set of vertices u whose
    variable x_u is true. The edges with both endpoints outside S are then covered
    by the polynomial-time repair of ``_repair_cover`` and redundant vertices are
    removed, so that the complement of the result is an independent set that
    cannot be extended. The assignment and its complement satisfy the same number
    of clauses; both are repaired and the smaller cover is returned.

    Args:
        working_graph: NetworkX graph without self-loops and isolated vertices.

    Returns:
        A set of vertices that is a vertex cover of ``working_graph``.
    """
    nodes = list(working_graph.nodes())
    n = len(nodes)
    adjacency = nx.to_scipy_sparse_array(working_graph, nodelist=nodes, weight=None, format="csr")
    indptr, indices = adjacency.indptr, adjacency.indices
    upper = adjacency.tocoo()
    mask = upper.row < upper.col
    edge_u, edge_v = upper.row[mask], upper.col[mask]

    rng = np.random.default_rng(SEED)
    vectors = _solve_sdp(n, indptr, indices, rng)
    assignment = _round_sdp(vectors, edge_u, edge_v, rng)

    best = None
    for truth in (assignment, ~assignment):
        cover = {nodes[i] for i in np.flatnonzero(truth)}
        outside = [nodes[i] for i in np.flatnonzero(~truth)]
        cover |= _repair_cover(working_graph.subgraph(outside))
        cover = _remove_redundant(working_graph, cover)
        if best is None or len(cover) < len(best):
            best = cover
    return best

def find_vertex_cover(graph):
    """
    Compute an approximate vertex cover for an undirected graph polynomial time.
    
    A vertex cover is a set of vertices such that every edge in the graph is incident 
    to at least one vertex in the set. This function finds an approximate solution
    through the 2-MINSAT semidefinite relaxation and rounding of Avidor and Zwick,
    followed by a polynomial-time repair of the uncovered edges.
    
    Args:
        graph (nx.Graph): Input undirected graph.
    
    Returns:
       set: A set of vertex indices representing the approximate vertex cover set.
             Returns an empty set if the graph is empty or has no edges.
             
    Raises:
        ValueError: If input is not a NetworkX Graph object.
    """

    if not isinstance(graph, nx.Graph):
        raise ValueError("Input must be an undirected NetworkX Graph.")
    
    if graph.number_of_nodes() == 0 or graph.number_of_edges() == 0:
        return set()
    
    working_graph = graph.copy()
    working_graph.remove_edges_from(list(nx.selfloop_edges(working_graph)))
    working_graph.remove_nodes_from(list(nx.isolates(working_graph)))
    
    if working_graph.number_of_nodes() == 0:
        return set()

    return vertex_cover_minsat(working_graph)

def find_vertex_cover_brute_force(graph):
    """
    Computes an exact minimum vertex cover in exponential time.

    Args:
        graph: A NetworkX Graph.

    Returns:
        A set of vertex indices representing the exact vertex cover, or None if the graph is empty.
    """

    if graph.number_of_nodes() == 0 or graph.number_of_edges() == 0:
        return None

    working_graph = graph.copy()
    working_graph.remove_edges_from(list(nx.selfloop_edges(working_graph)))
    working_graph.remove_nodes_from(list(nx.isolates(working_graph)))
    
    if working_graph.number_of_nodes() == 0:
        return set()

    n_vertices = len(working_graph.nodes())

    for k in range(1, n_vertices + 1): # Iterate through all possible sizes of the cover
        for candidate in itertools.combinations(working_graph.nodes(), k):
            cover_candidate = set(candidate)
            if utils.is_vertex_cover(working_graph, cover_candidate):
                return cover_candidate
                
    return None



def find_vertex_cover_approximation(graph):
    """
    Computes an approximate vertex cover in polynomial time with an approximation ratio of at most 2 for undirected graphs.

    Args:
        graph: A NetworkX Graph.

    Returns:
        A set of vertex indices representing the approximate vertex cover, or None if the graph is empty.
    """

    if graph.number_of_nodes() == 0 or graph.number_of_edges() == 0:
        return None

    #networkx doesn't have a guaranteed minimum vertex cover function, so we use approximation
    vertex_cover = nx.approximation.vertex_cover.min_weighted_vertex_cover(graph)
    return vertex_cover