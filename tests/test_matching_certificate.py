import unittest
from unittest.mock import patch

import networkx as nx

from varela import algorithm
from varela.utils import is_vertex_cover


class MatchingCertificateTests(unittest.TestCase):
    def test_matching_candidate_rescues_stalled_star(self):
        graph = nx.star_graph(2)
        info = {}
        with (
            patch.object(algorithm, "c9_cover", return_value={1, 2}),
            patch.object(algorithm, "_improve", return_value={1, 2}),
        ):
            self.assertEqual(algorithm.find_vertex_cover(graph, info=info), {0})
        self.assertEqual((info["matching_size"], info["matching_cover_size"]), (1, 1))
        self.assertEqual((info["r"], info["z"], info["lower_bound"]), (1, 0, 1))

    def test_tie_retains_improved_cover(self):
        graph = nx.path_graph(2)
        matched = algorithm._prune_adj(graph.adj, {0, 1})
        improved = {0, 1} - matched
        with patch.object(algorithm, "_improve", return_value=improved):
            self.assertEqual(algorithm.find_vertex_cover(graph), improved)

    def test_mixed_components_and_cleanup(self):
        graph = nx.MultiGraph(nx.disjoint_union(nx.complete_graph(3), nx.star_graph(2)))
        graph.add_edge(0, 1)
        graph.add_edge("loop", "loop")
        graph.add_node("isolate")
        before = list(graph.edges(keys=True))
        info = {}
        cover = algorithm.find_vertex_cover(graph, info=info)

        self.assertEqual(list(graph.edges(keys=True)), before)
        self.assertEqual((info["matching_size"], info["matching_cover_size"]), (2, 3))
        self.assertEqual((info["r"], info["z"], info["lower_bound"]), (2, 1, 3))
        self.assertTrue(info["ratio_certified"])
        cleaned = nx.Graph(graph)
        cleaned.remove_edges_from(list(nx.selfloop_edges(cleaned)))
        tau = len(algorithm.find_vertex_cover_brute_force(cleaned))
        self.assertTrue(is_vertex_cover(cleaned, cover))
        self.assertLessEqual(info["lower_bound"], tau)
        self.assertLessEqual(len(cover) + info["r"] + info["z"], 2 * tau)

    def test_edgeless_certificate_is_reset(self):
        graph = nx.Graph([(1, 1)])
        info = {"lower_bound": 42}
        self.assertEqual(algorithm.find_vertex_cover(graph, info=info), set())
        self.assertEqual(
            info,
            dict(matching_size=0, matching_cover_size=0, r=0, z=0, lower_bound=0, ratio_certified=True),
        )

    def test_z_certifies_triangle_where_matching_alone_fails(self):
        info = {}
        cover = algorithm.find_vertex_cover(nx.complete_graph(3), info=info)
        self.assertEqual(len(cover), 2)
        self.assertLess(1_999_999_999 * info["matching_size"], 1_000_000_000 * len(cover))
        self.assertEqual(info["lower_bound"], 2)
        self.assertTrue(info["ratio_certified"])
