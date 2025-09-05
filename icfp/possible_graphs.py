import copy
import json
import random
from typing import Optional

from icfp import api


class KConnectedGraph:
    def __init__(self) -> None:
        self.k: int = 6
        self.colors: dict[int, int] = {}
        self.adj: dict[int, list[int | None]] = {}
        self._next_id: int = 0

    def copy(self) -> "KConnectedGraph":
        g = KConnectedGraph()
        g.colors = dict(self.colors)
        g.adj = {u: list(adj_nodes) for u, adj_nodes in self.adj.items()}
        g._next_id = self._next_id
        return g

    def try_connect(self, node_a: int, door_a: int, node_b: int, door_b: int) -> bool:
        if self.adj[node_a][door_a] is not None or self.adj[node_b][door_b] is not None:
            return False
        self.adj[node_a][door_a] = node_b
        self.adj[node_b][door_b] = node_a
        return True

    def to_adj(self) -> dict[int, tuple[int, list[int | None]]]:
        return {u: (self.colors[u], list(self.adj[u])) for u in self.adj}

    def new_node(self, color: int) -> int:
        nid = self._next_id
        self._next_id += 1
        self.colors[nid] = color
        self.adj[nid] = [None] * self.k
        return nid


def generate_all_graphs(
    route: list[int],
    results: list[int],
    n: int = 3,
    max_graphs: Optional[int] = None,
) -> list[dict[int, tuple[int, list[int | None]]]]:
    if n < 1:
        return []

    g0 = KConnectedGraph()
    start = g0.new_node(results[0])

    out: list[dict[int, tuple[int, list[int | None]]]] = []

    def free_ports(node_id: int, graph: KConnectedGraph) -> list[int]:
        return [i for i, port in enumerate(graph.adj[node_id]) if port is None]

    def backtrack(i: int, node_a: int, graph: KConnectedGraph) -> None:
        if max_graphs is not None and len(out) >= max_graphs:
            return
        if i == len(route):
            out.append(graph.to_adj())
            return

        door_a = route[i]
        next_color = results[i + 1]
        adj = graph.adj[node_a]

        # if this port already wired, use it
        if adj[door_a] is not None:
            node_b = adj[door_a]
            if node_b is None or graph.colors.get(node_b, -1) != next_color:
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


def output_graph(graph: dict[int, tuple[int, list[int | None]]], starting_room: int):
    all_conns = []
    graph2 = copy.deepcopy(graph)

    for from_, (_color, conns) in graph2.items():
        for idx, to in enumerate(conns):
            if to is None:
                continue
            _, to_conns = graph2[to]
            ridx = to_conns.index(from_)
            to_conns[ridx] = None
            conns[idx] = None
            all_conns.append(((from_, idx), (to, ridx)))

    return dict(
        rooms=[color for color, _ in graph.values()],
        startingRoom=starting_room,
        connections=[
            {"from": dict(room=r0, door=r1), "to": dict(room=r2, door=r3)}
            for (r0, r1), (r2, r3) in all_conns
        ],
    )


def graph_fullness_key(graph: dict[int, tuple[int, list[int | None]]]) -> tuple:
    total_wired = 0
    per_node = []
    single_port_loops = 0

    for u, (_, adj) in graph.items():
        wired = sum(1 for x in adj if x is not None)
        total_wired += wired
        per_node.append(wired)
        self_slots = [i for i, v in enumerate(adj) if v == u]
        if len(self_slots) == 1:
            single_port_loops += 1

    per_node.sort(reverse=True)
    return (total_wired, tuple(per_node), -single_port_loops)


if __name__ == "__main__":
    puzz = api.API()
    puzz.select("primus")

    n = 6
    paths = ["".join(str(random.randint(0, 5)) for _ in range(18 * n))]
    print(f"{paths}")
    res = puzz.explore(paths)
    print(json.dumps(res, indent=4))

    route = [int(ch) for ch in paths[0]]
    print(f"{route}")

    rslts = res["results"][0]
    print(f"{rslts}")

    graphs = generate_all_graphs(route, rslts, n=n, max_graphs=2)

    print(f"Generated {len(graphs)} graph(s)")

    graphs_sorted = sorted(graphs, key=graph_fullness_key, reverse=True)

    if graphs_sorted:
        G0 = graphs_sorted[0]
        root_color = rslts[0]
        start_id = min(u for u, (c, _) in G0.items() if c == root_color)
        print(f"Using startingRoom={start_id} (color {root_color})")

        for i, graph in enumerate(graphs_sorted, 1):
            print(f"\nGraph #{i} (score={graph_fullness_key(graph)})")
            for node_id, (color, adj) in graph.items():
                print(f"{node_id}: color={color}, adj={adj}")

        print(puzz.guess(output_graph(G0, starting_room=start_id)))
    else:
        print("No graphs found; consider raising n or disabling symmetry breaking.")
