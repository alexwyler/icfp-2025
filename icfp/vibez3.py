from __future__ import annotations

import json
import random
from dataclasses import dataclass
from itertools import permutations
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple, cast

from z3 import (
    And,
    ArithRef,
    BoolRef,
    BoolVal,
    Distinct,
    Int,
    IntVal,
    ModelRef,
    Not,
    Or,
    Solver,
    Sum,
    sat,
)

from icfp import api

# ------------- z3 helpers to keep Pylance happy -------------


# helpers to keep Pylance happy
def zall(xs: Sequence[BoolRef]) -> BoolRef:
    return cast(BoolRef, And(xs[0], *xs[1:]) if xs else BoolVal(True))


def zany(xs: Sequence[BoolRef]) -> BoolRef:
    return cast(BoolRef, Or(xs[0], *xs[1:]) if xs else BoolVal(False))


@dataclass(frozen=True)
class ProblemSpec:
    n_vertices: int = 6
    n_colors: int = 4
    n_ports: int = 6  # ports 0..5


@dataclass
class Vars:
    color: List[ArithRef]  # color[v] ∈ {0..C-1}
    nxt: List[
        List[ArithRef]
    ]  # nxt[u][p] ∈ {0..n-1}, where taking port p at u sends you to nxt[u][p]


def build_variables(spec: ProblemSpec) -> Vars:
    n, P = spec.n_vertices, spec.n_ports
    color: List[ArithRef] = [Int(f"c_{v}") for v in range(n)]
    nxt: List[List[ArithRef]] = [[Int(f"nxt_{u}_{p}") for p in range(P)] for u in range(n)]
    return Vars(color=color, nxt=nxt)


def base_constraints(spec: ProblemSpec, X: Vars, enforce_undirected: bool = True) -> List[BoolRef]:
    cons: List[BoolRef] = []
    n, C, P = spec.n_vertices, spec.n_colors, spec.n_ports

    # domains
    for v in range(n):
        cons += [X.color[v] >= IntVal(0), X.color[v] < IntVal(C)]
    for u in range(n):
        for p in range(P):
            cons += [X.nxt[u][p] >= IntVal(0), X.nxt[u][p] < IntVal(n)]

    if enforce_undirected:
        # For every (u,p), require existence of some q s.t. nxt[nxt[u][p]][q] == u.
        # Encode via case split to avoid symbolic indexing:
        for u in range(n):
            for p in range(P):
                exists_return: List[BoolRef] = []
                for v in range(n):
                    # if nxt[u][p] == v then (∨_q nxt[v][q] == u)
                    back: List[BoolRef] = [X.nxt[v][q] == IntVal(u) for q in range(P)]
                    exists_return.append(zall([X.nxt[u][p] == IntVal(v), zany(back)]))
                cons.append(zany(exists_return))
    return cons


# ------------- Path observations -------------


@dataclass(frozen=True)
class PathObservation:
    ports: Sequence[int]  # length L (0..5)
    colors: Sequence[int]  # length L+1, colors[0] is root color, then arrival colors
    name: str = "obs"


def _color_at_node_equals(
    spec: ProblemSpec, X: Vars, node_var: ArithRef, color_val: int
) -> BoolRef:
    n = spec.n_vertices
    cases: List[BoolRef] = []
    for u in range(n):
        cases.append(zall([node_var == IntVal(u), X.color[u] == IntVal(color_val)]))
    return zany(cases)


def add_path_constraints(
    spec: ProblemSpec,
    X: Vars,
    observations: Sequence[PathObservation],
    root_idx: int = 0,
) -> List[BoolRef]:
    cons: List[BoolRef] = []
    n, P = spec.n_vertices, spec.n_ports

    for i, obs in enumerate(observations):
        L = len(obs.ports)
        assert len(obs.colors) == L + 1, "colors must include root: len(colors) == len(ports) + 1"

        nodes: List[ArithRef] = [Int(f"{obs.name}{i}_t{t}") for t in range(L + 1)]
        cons.append(nodes[0] == IntVal(root_idx))
        for t in range(L + 1):
            cons += [nodes[t] >= IntVal(0), nodes[t] < IntVal(n)]

        # colors along the walk
        for t, c in enumerate(obs.colors):
            cons.append(_color_at_node_equals(spec, X, nodes[t], c))

        # transitions
        for t, p_t in enumerate(obs.ports):
            assert 0 <= p_t < P
            per_u: List[BoolRef] = []
            for u in range(n):
                per_u.append(zall([nodes[t] == IntVal(u), nodes[t + 1] == X.nxt[u][p_t]]))
            cons.append(zany(per_u))

    return cons


# ------------- Orbit-block uniqueness (port-preserving) -------------

Permutation = Tuple[int, ...]

# ======== scalable uniqueness (no n! orbit) ========

from typing import Iterable, List, Optional, Sequence, Tuple

from z3 import And, BoolRef, Int, IntVal, ModelRef, Not, Solver, sat

# Reuse your zall/zany helpers already defined in this file.


def _model_to_arrays(m: ModelRef, n: int, P: int) -> Tuple[List[int], List[List[int]]]:
    """Read colors[v] and nxt[u][p] from the Z3 model using your variable names."""
    colors = [int(m.eval(Int(f"c_{v}")).as_long()) for v in range(n)]
    nxt = [[int(m.eval(Int(f"nxt_{u}_{p}")).as_long()) for p in range(P)] for u in range(n)]
    return colors, nxt


def _canonical_key(colors: List[int], nxt: List[List[int]]) -> str:
    """
    Canonicalize the port-preserving digraph by inserting a port node (u,p)
    so parallel edges disappear. Prefer igraph; fallback uses NetworkX WL hash
    on a DiGraph (supported).
    """
    n, P = len(colors), len(nxt[0])

    try:
        import igraph as ig  # fastest / true canonical permutation

        N = n + n * P
        g = ig.Graph(n=N, directed=True)
        vcolor = [100 + c for c in colors] + [p for u in range(n) for p in range(P)]
        edges = []
        for u in range(n):
            for p in range(P):
                port_node = n + u * P + p
                edges.append((u, port_node))  # u -> (u,p)
                edges.append((port_node, nxt[u][p]))  # (u,p) -> v
        g.add_edges(edges)
        perm = g.canonical_permutation(colors=vcolor)
        triples = [(perm[u], p, perm[nxt[u][p]]) for u in range(n) for p in range(P)]
        triples.sort()
        room_cols = tuple(vcolor[perm[u]] for u in range(n))
        return repr(triples) + "|" + repr(room_cols)

    except Exception:
        # Fallback: NetworkX WL hash on a DiGraph (NOT MultiDiGraph)
        import networkx as nx

        G = nx.DiGraph()
        for u in range(n):
            G.add_node(("r", u), color=100 + colors[u])  # room node with its color
            for p in range(P):
                G.add_node(("p", u, p), color=p)  # port node colored by p
                G.add_edge(("r", u), ("p", u, p))
                G.add_edge(("p", u, p), ("r", nxt[u][p]))
        return nx.weisfeiler_lehman_graph_hash(G, node_attr="color")


def _lex_leq(xs: Sequence[ArithRef], ys: Sequence[ArithRef]) -> BoolRef:
    clauses: List[BoolRef] = []
    prefix_equal: List[BoolRef] = []
    for i in range(len(xs)):
        clauses.append(And(*(prefix_equal + [xs[i] <= ys[i]])))
        prefix_equal.append(xs[i] == ys[i])
    return zany(clauses)


def symmetry_breakers(spec: ProblemSpec, X: Vars) -> List[BoolRef]:
    """Lex-order rooms by (color, nxt-row)."""
    n, P = spec.n_vertices, spec.n_ports
    cons: List[BoolRef] = []
    for i in range(n - 1):
        key_i = [X.color[i]] + [X.nxt[i][p] for p in range(P)]
        key_j = [X.color[i + 1]] + [X.nxt[i + 1][p] for p in range(P)]
        cons.append(_lex_leq(key_i, key_j))
    return cons


def _block_exact_model(spec: ProblemSpec, X: Vars, m: ModelRef) -> BoolRef:
    """Block exactly this labeled assignment (not its orbit)."""
    n, P = spec.n_vertices, spec.n_ports
    eqs: List[BoolRef] = []
    for v in range(n):
        eqs.append(X.color[v] == IntVal(int(m[X.color[v]].as_long())))
    for u in range(n):
        for p in range(P):
            eqs.append(X.nxt[u][p] == IntVal(int(m[X.nxt[u][p]].as_long())))
    # Using zall avoids Pylance's bool/Probe typing edge cases
    return Not(zall(eqs))


def unique_up_to_port_iso(
    spec: ProblemSpec,
    addl: Callable[[ProblemSpec, Vars], Iterable[BoolRef]],
    perms: Optional[Sequence[Tuple[int, ...]]] = None,  # unused; kept for drop-in compatibility
    *,
    max_models: int = 10000,  # safety cap inside one iso-class
) -> Tuple[bool, ModelRef, Optional[ModelRef]]:
    """
    Scalable uniqueness check:
      - enumerate models, blocking ONLY exact labelings,
      - compare canonical forms to detect a second iso-class.

    Returns (is_unique, representative_model, counterexample_if_any).
    """
    # Build a fresh solver (we don't use your old orbit-block machinery)
    s = Solver()
    X = build_variables(spec)
    # Base constraints + caller-provided extras (paths, etc.)
    s.add(base_constraints(spec, X))
    s.add(list(addl(spec, X)))

    if s.check() != sat:
        raise AssertionError("UNSAT with given constraints.")

    n, P = spec.n_vertices, spec.n_ports

    m0 = s.model()
    colors0, nxt0 = _model_to_arrays(m0, n, P)
    key0 = _canonical_key(colors0, nxt0)

    # Enumerate all labelings within this iso-class, or until we find a different class
    seen = 0
    s.add(_block_exact_model(spec, X, m0))
    while seen < max_models and s.check() == sat:
        m = s.model()
        colors, nxt = _model_to_arrays(m, n, P)
        key = _canonical_key(colors, nxt)
        if key != key0:
            # Found a genuinely non-isomorphic model
            return (False, m0, m)
        s.add(_block_exact_model(spec, X, m))
        seen += 1

    # No non-isomorphic model found
    return (True, m0, None)


def _color_at_node_equals(
    spec: ProblemSpec, X: Vars, node_var: ArithRef, color_val: int
) -> BoolRef:
    n = spec.n_vertices
    cases: List[BoolRef] = []
    for u in range(n):
        cases.append(zall([node_var == IntVal(u), X.color[u] == IntVal(color_val)]))
    return zany(cases)


def _color_var_of_impl(spec: ProblemSpec, X: Vars) -> Callable[[ArithRef, int], BoolRef]:
    def _impl(node_var: ArithRef, color_val: int) -> BoolRef:
        return _color_at_node_equals(spec, X, node_var, color_val)

    return _impl


def attach_helpers(spec: ProblemSpec, X: Vars) -> None:
    setattr(X, "color_var_of", _color_var_of_impl(spec, X))  # type: ignore[attr-defined]


ExtraConstraints = Callable[[ProblemSpec, Vars], Iterable[BoolRef]]


def solve_one(spec: ProblemSpec, addl: ExtraConstraints) -> Tuple[ModelRef, Solver, Vars]:
    s = Solver()
    X = build_variables(spec)
    attach_helpers(spec, X)
    s.add(base_constraints(spec, X))
    s.add(list(addl(spec, X)))
    if s.check() != sat:
        raise AssertionError("UNSAT with given constraints.")
    return s.model(), s, X


# ------------- Ground-truth graph + path generation -------------


@dataclass(frozen=True)
class GroundTruth:
    colors: List[int]  # len 6, values 0..3
    port_uv: List[
        List[Optional[int]]
    ]  # port_uv[u][v] = port index at u for neighbor v (None if u==v)
    next_by_port: List[List[Optional[int]]]  # next_by_port[u][p] = neighbor v or None if p unused


def random_graph(seed: int = 7) -> GroundTruth:
    rng = random.Random(seed)
    n = 6
    ports = list(range(6))

    # Colors 0..3 (allow repeats)
    colors = [rng.randrange(4) for _ in range(n)]

    port_uv: List[List[Optional[int]]] = [[None] * n for _ in range(n)]
    next_by_port: List[List[Optional[int]]] = [[None] * 6 for _ in range(n)]

    for u in range(n):
        # choose unused port
        unused = rng.randrange(6)
        # assign the other 5 ports randomly to the 5 neighbors
        available = [p for p in ports if p != unused]
        rng.shuffle(available)
        k = 0
        for v in range(n):
            if v == u:
                continue
            p = available[k]
            k += 1
            port_uv[u][v] = p
            next_by_port[u][p] = v
        # unused remains None in next_by_port[u][unused]
    return GroundTruth(colors=colors, port_uv=port_uv, next_by_port=next_by_port)


def schedule_covering_path(
    gt: GroundTruth, length: int = 36, root: int = 0, seed: int = 13
) -> List[int]:
    """
    Build a ports sequence of given length that *covers* every used (u,port) at least once,
    chaining tests across nodes with minimal overhead.
    """
    rng = random.Random(seed)
    n = 6

    # For each node, list of ports to test (exclude unused None)
    to_test: Dict[int, List[int]] = {
        u: [p for p, v in enumerate(gt.next_by_port[u]) if v is not None] for u in range(n)
    }
    # Randomize test order per node
    for u in range(n):
        rng.shuffle(to_test[u])

    ports_seq: List[int] = []
    cur = root

    def pick_move_to(target: int) -> int:
        """Return the port at cur that goes to 'target'."""
        for p, v in enumerate(gt.next_by_port[cur]):
            if v == target:
                return p
        raise RuntimeError("No move possible (shouldn't happen in K6).")

    # Cover all tests first (up to length budget), then fill remainder with arbitrary valid moves
    pend = sum(len(ps) for ps in to_test.values())
    while pend > 0 and len(ports_seq) < length:
        if to_test[cur]:
            p = to_test[cur].pop()
            ports_seq.append(p)
            nxt = gt.next_by_port[cur][p]
            assert nxt is not None
            cur = nxt
            pend = sum(len(ps) for ps in to_test.values())
        else:
            # move to a node that still has tests
            targets = [u for u in range(n) if to_test[u]]
            if not targets:
                break
            t = rng.choice(targets)
            p_move = pick_move_to(t)
            ports_seq.append(p_move)
            cur = t

    # Pad to exact length with simple valid hops (bounce between cur and root)
    while len(ports_seq) < length:
        # hop to root if not there; else hop to some neighbor (choose first valid port)
        if cur != root:
            p_back = pick_move_to(root)
            ports_seq.append(p_back)
            cur = root
        else:
            # pick any non-None port from root
            for p, v in enumerate(gt.next_by_port[root]):
                if v is not None:
                    ports_seq.append(p)
                    cur = v
                    break
    return ports_seq


def colors_for_path(gt: GroundTruth, ports_seq: Sequence[int], root: int = 0) -> List[int]:
    colors: List[int] = []
    cur = root
    for p in ports_seq:
        nxt = gt.next_by_port[cur][p]
        if nxt is None:
            raise ValueError(f"Path hits unused port {p} at node {cur}")
        colors.append(gt.colors[nxt])
        cur = nxt
    return colors


# ------------- Wire it together -------------


def collect_until_unique(
    puzz,  # your api.API() object
    problem_name: str = "primus",
    n: int = 6,  # number of nodes
    steps_per_node: int = 18,  # your “18 * n” per path choice
    root_idx: int = 0,
    max_paths: int = 6,  # safety cap
    rng: random.Random | None = None,
) -> Tuple[bool, List[PathObservation]]:
    """
    Repeatedly query the puzzle with a new random path of length steps_per_node*n.
    After each result, accumulate constraints and check uniqueness up to port-preserving isomorphism.
    Returns (is_unique, paths).
    """
    rng = rng or random.Random()
    puzz.select(problem_name)

    paths: List[PathObservation] = []
    L = steps_per_node * n  # total steps per sample path

    for k in range(1, max_paths + 1):
        # 1) sample a fresh random path (0..5 per step)
        ports = [rng.randint(0, 5) for _ in range(L)]
        ports_str = "".join(map(str, ports))
        print(f"[path {k}] ports={ports_str}")

        # 2) query the puzzle (expects colors root-inclusive, len = L+1)
        res = puzz.explore([ports_str])
        colors = res["results"][0]
        print(f"[path {k}] colors({len(colors)})={colors[:12]}{'...' if len(colors)>12 else ''}")

        # sanity: API should give L+1 colors: [color(root), color(v1), ..., color(vL)]
        assert (
            len(colors) == len(ports) + 1
        ), f"API returned {len(colors)} colors, expected {len(ports)+1}"

        # 3) accumulate and check uniqueness
        paths.append(PathObservation(ports=ports, colors=colors, name=f"P{k}"))

        def addl(spec: ProblemSpec, X: Vars) -> Iterable[BoolRef]:
            cons: List[BoolRef] = []
            cons += add_path_constraints(spec, X, paths, root_idx=0)
            cons += symmetry_breakers(spec, X)  # ← optional, but helps a lot
            return cons

        is_unique, w0, w1 = unique_up_to_port_iso(ProblemSpec(), addl=addl)
        print(f"[path {k}] unique up to port-preserving iso? {is_unique}")
        if is_unique:
            print(f"✅ Unique after {k} path(s).")
            payload = build_guess_payload_from_model(w0, starting_room=0)
            # Your API wrapper might accept just the map dict:
            print(puzz.guess(payload))
            return True, paths

    print(f"⚠️ Reached max_paths={max_paths} without uniqueness.")
    return False, paths


def model_to_arrays(
    m: ModelRef, n_vertices: int = 6, n_ports: int = 6
) -> Tuple[List[int], List[List[int]]]:
    """
    Read `colors[v]` and `nxt[u][p]` from a solved model.
    Assumes variable names: c_0..c_{n-1}, nxt_u_p for u in 0..n-1, p in 0..P-1
    """
    colors: List[int] = []
    for v in range(n_vertices):
        val = m.eval(Int(f"c_{v}"))
        colors.append(int(val.as_long()))

    nxt: List[List[int]] = []
    for u in range(n_vertices):
        row: List[int] = []
        for p in range(n_ports):
            val = m.eval(Int(f"nxt_{u}_{p}"))
            row.append(int(val.as_long()))
        nxt.append(row)

    return colors, nxt


# ---------- 2) Pair doors into undirected connections ----------


def build_connections_from_nxt(
    nxt: List[List[int]],
) -> List[Dict[str, Dict[str, int]]]:
    """
    Given nxt[u][p] = v (destination room when taking door p at room u),
    produce a 1-to-1 pairing of 'doors' into undirected connections:

    - For u != v: pair each (u,p) with a *free* q at v where nxt[v][q] == u.
    - For self-loops u == v: pair the self-loop doors on u in disjoint pairs.
      If there's an odd one left, it pairs with itself (rare; allowed as fallback).

    Returns the exact structure expected in the API:
      [{"from": {"room": u, "door": p}, "to": {"room": v, "door": q}}, ...]
    """
    n = len(nxt)
    P = len(nxt[0])
    used = [[False] * P for _ in range(n)]
    conns: List[Dict[str, Dict[str, int]]] = []

    def take_pair(u: int, p: int, v: int, q: int) -> None:
        used[u][p] = True
        used[v][q] = True
        conns.append(
            {
                "from": {"room": u, "door": p},
                "to": {"room": v, "door": q},
            }
        )

    # 1) Handle inter-room edges first (u != v)
    for u in range(n):
        for p in range(P):
            if used[u][p]:
                continue
            v = nxt[u][p]
            if v != u:
                # find a free return door q on v that leads back to u
                q_sel: Optional[int] = None
                for q in range(P):
                    if not used[v][q] and nxt[v][q] == u:
                        q_sel = q
                        break
                if q_sel is None:
                    # This shouldn't happen if your constraints enforce "undirectedness with multiplicity".
                    raise ValueError(f"No free return door for inter-room edge ({u},{p}) -> {v}")
                take_pair(u, p, v, q_sel)

    # 2) Handle self-loops (u == v): pair free self-loop doors on each room
    for u in range(n):
        self_ports = [p for p in range(P) if not used[u][p] and nxt[u][p] == u]
        # pair them off arbitrarily
        while len(self_ports) >= 2:
            p = self_ports.pop()
            q = self_ports.pop()
            take_pair(u, p, u, q)
        if len(self_ports) == 1:
            # degenerate fallback: pair a door with itself if odd count
            p = self_ports.pop()
            take_pair(u, p, u, p)

    # 3) Sanity: every (room,door) should be used exactly once
    # (Optional; comment out if you prefer to skip strict checking.)
    for u in range(n):
        for p in range(P):
            if not used[u][p]:
                raise AssertionError(f"Unpaired door remains at (room={u}, door={p})")

    return conns


# ---------- 3) Final payload builder ----------


def build_guess_payload_from_model(
    m: ModelRef,
    starting_room: int = 0,
    n_vertices: int = 6,
    n_ports: int = 6,
) -> Dict[str, object]:
    """
    Convert the solved Z3 model into the POST /guess map payload.
    """
    colors, nxt = model_to_arrays(m, n_vertices=n_vertices, n_ports=n_ports)
    connections = build_connections_from_nxt(nxt)
    return {
        "rooms": colors,  # list[int] of length n_vertices
        "startingRoom": starting_room,  # your chosen root index
        "connections": connections,  # list[{"from":{room,door},"to":{room,door}}]
    }


# ---------- example main ----------

if __name__ == "__main__":

    puzz = api.API()
    ok, paths = collect_until_unique(
        puzz,
        problem_name="primus",
        n=6,
        steps_per_node=18,  # your 18*n
        root_idx=0,
        max_paths=100,
        rng=random.Random(1234),  # optional determinism
    )

    print("\nFinal status:", "Unique ✅" if ok else "Not unique yet ❌")
    print("\n# --- Observations to reuse ---")
    for i, obs in enumerate(paths, 1):
        print(f"P{i}_ports  = {list(obs.ports)}")
        print(f"P{i}_colors = {list(obs.colors)}")
