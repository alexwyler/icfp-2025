from typing import Dict, List, Optional, Tuple


class KConnectedGraph:
    def __init__(self) -> None:
        self.k: int = 6
        self.colors: Dict[str, int] = {}
        self.adj: Dict[str, List[str]] = {}
        self._next_id: int = 0

    def copy(self) -> "KConnectedGraph":
        g = KConnectedGraph()
        g.colors = dict(self.colors)
        g.adj = {u: list(adj_nodes) for u, adj_nodes in self.adj.items()}
        g._next_id = self._next_id
        return g

    def new_node(self, color: int) -> str:
        nid = f"n{self._next_id}"
        self._next_id += 1
        self.colors[nid] = color
        self.adj[nid] = [""] * self.k
        return nid

    def try_connect(self, node_a: str, door_a: int, node_b: str, door_b: int) -> bool:
        if self.adj[node_a][door_a] != "" or self.adj[node_b][door_b] != "":
            return False
        self.adj[node_a][door_a] = node_b
        self.adj[node_b][door_b] = node_a
        return True

    def to_adj(self) -> Dict[str, Tuple[int, List[str]]]:
        return {u: (self.colors[u], list(self.adj[u])) for u in self.adj}


def generate_all_graphs(
    route: List[int],
    results: List[int],
    n: int = 3,
    max_graphs: Optional[int] = None,
) -> List[Dict[str, Tuple[int, List[str]]]]:
    if n < 1:
        return []

    g0 = KConnectedGraph()
    start = g0.new_node(results[0])

    out: List[Dict[str, Tuple[int, List[str]]]] = []

    def free_ports(node_id: str, graph: KConnectedGraph) -> List[int]:
        return [i for i, port in enumerate(graph.adj[node_id]) if port == ""]

    def backtrack(i: int, node_a: str, graph: KConnectedGraph) -> None:
        if max_graphs is not None and len(out) >= max_graphs:
            return
        if i == len(route):
            out.append(graph.to_adj())
            return

        door_a = route[i]
        next_color = results[i + 1]
        adj = graph.adj[node_a]

        # if this port already wired, use it
        if adj[door_a] != "":
            node_b = adj[door_a]
            if graph.colors.get(node_b, -1) != next_color:
                return
            backtrack(i + 1, node_b, graph)
            return

        # else reuse existing nodes
        for node_b, color in graph.colors.items():
            if color != next_color:
                continue
            for door_b in free_ports(node_b, graph):
                g2 = graph.copy()
                if g2.try_connect(node_a, door_a, node_b, door_b):
                    backtrack(i + 1, node_b, g2)
                    if max_graphs is not None and len(out) >= max_graphs:
                        return

        # else create new nodes
        if len(graph.adj) < n:
            for door_b in range(graph.k):
                g2 = graph.copy()
                node_b = g2.new_node(next_color)
                if g2.try_connect(node_a, door_a, node_b, door_b):
                    backtrack(i + 1, node_b, g2)
                    if max_graphs is not None and len(out) >= max_graphs:
                        return

    backtrack(0, start, g0)
    return out


if __name__ == "__main__":
    # fmt: off
    route = [3, 1, 0, 5, 2, 4, 0, 1, 3, 2, 0, 5, 4, 3, 1, 0, 2, 2, 1, 5, 4, 0, 3, 2, 5, 1, 4, 0, 3, 5, 2, 1, 4, 0, 3, 1, 5, 4, 2]
    results = [0, 1, 0, 2, 0, 1, 1, 2, 0, 1, 0, 2, 0, 2, 1, 0, 2, 1, 0, 2, 0, 2, 0, 1, 0, 0, 2, 2, 0, 1, 1, 0, 2, 2, 0, 1, 0, 0, 2, 1]
    # fmt: on
    graphs = generate_all_graphs(route, results, n=3, max_graphs=10)
    print(f"Generated {len(graphs)} graph(s)")
    for i, graph in enumerate(graphs, 1):
        print(f"\nGraph #{i}")
        for node_id, (color, adj) in graph.items():
            print(f"{node_id}: color={color}, adj={adj}")
