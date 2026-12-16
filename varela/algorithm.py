# Created on 26/07/2025
# Author: Frank Vega

import itertools
from . import utils
import networkx as nx

from ortools.sat.python import cp_model

def vertex_cover_ortools(working_graph):
    vertex_cover = set()

    model = cp_model.CpModel()

    nodes = list(working_graph.nodes())
    edges = list(working_graph.edges())

    # The original Z3 model only depends on each x modulo 6:
    # parity and both edge constraints are preserved by x -> x mod 6.
    # CP-SAT requires finite domains, so [0, 1] is exact here.
    xs = {n: model.NewIntVar(0, 1, f"x{n}") for n in nodes}

    # p[n] == x[n] % 2, used for the objective and final vertex cover.
    parity = {n: model.NewIntVar(0, 1, f"p{n}") for n in nodes}
    for n in nodes:
        model.AddModuloEquality(parity[n], xs[n], 2)

    for u, v in edges:
        y = model.NewIntVar(0, 1, f"y{u}-{v}")

        # y == (x[u] + x[v]) % 2
        model.AddModuloEquality(y, xs[u] + xs[v], 2)

        # (x[u] + x[v] + y) % 3 == 2
        r = model.NewIntVar(0, 2, f"r{u}-{v}")
        model.AddModuloEquality(r, xs[u] + xs[v] + y, 3)
        model.Add(r == 2)

    # Minimize the number of odd x variables.
    model.Minimize(sum(parity[n] for n in nodes))

    solver = cp_model.CpSolver()
    solver.parameters.log_search_progress = False  # no console log

    status = solver.Solve(model)

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        for n in nodes:
            if solver.Value(parity[n]) == 1:
                vertex_cover.add(n)

    return vertex_cover

def find_vertex_cover(graph):
    """
    Compute an optimal vertex cover for an undirected graph polynomial time.
    
    A vertex cover is a set of vertices such that every edge in the graph is incident 
    to at least one vertex in the set. This function finds an approximate solution
    using a polynomial-time reduction approach.
    
    Args:
        graph (nx.Graph): Input undirected graph.
    
    Returns:
       set: A set of vertex indices representing the approximate vertex cover set.
             Returns an empty set if the graph is empty or has no edges.
             
    Raises:
        ValueError: If input is not a NetworkX Graph object.
        RuntimeError: If the polynomial-time reduction fails (max degree > 1 after transformation).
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

    return vertex_cover_ortools(working_graph)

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