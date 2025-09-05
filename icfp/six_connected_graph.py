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
