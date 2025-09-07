from __future__ import annotations

import builtins
import json
import random
import traceback
from dataclasses import dataclass
from itertools import permutations
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple, cast

from z3 import (
    And,
    ApplyResult,
    ArithRef,
    Array,
    ArrayRef,
    AstRef,
    BoolRef,
    BoolVal,
    Distinct,
    FreshBool,
    FuncDeclRef,
    Goal,
    Implies,
    Int,
    IntSort,
    IntVal,
    ModelRef,
    Not,
    Or,
    Select,
    Solver,
    SolverFor,
    Sum,
    Tactic,
    sat,
    set_param,
)

set_param("parallel.enable", True)  # allow internal parallelism
set_param("sat.threads", 6)  # SAT engine worker threads (if used)
set_param("smt.random_seed", 13)  # reproducibility/perturbation
set_param("sat.random_seed", 13)
set_param("smt.relevancy", 2)  # more aggressive relevance propagation
set_param("rewriter.arith_ineq_lhs", True)  # normalize inequalities
set_param("parallel.enable", True)
set_param("verbose", 0)
set_param("trace", False)


# set maximum threads (use however many cores you want)
set_param("parallel.threads.max", 6)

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
    color: List[ArithRef]  # color[v] ∈ 0..C-1
    nxt_arr: List[ArrayRef]  # NXT[p]: Int → Int, maps room u ↦ v


def build_variables(spec: ProblemSpec) -> Vars:
    n, P = spec.n_vertices, spec.n_ports
    color = [Int(f"c_{v}") for v in range(n)]
    # one array per port
    nxt_arr = [Array(f"nxt_p{p}", IntSort(), IntSort()) for p in range(P)]
    return Vars(color=color, nxt_arr=nxt_arr)


def base_constraints(spec: ProblemSpec, X: Vars, enforce_undirected: bool = False) -> List[BoolRef]:
    cons: List[BoolRef] = []
    n, C, P = spec.n_vertices, spec.n_colors, spec.n_ports

    # colors in range
    for v in range(n):
        cons += [X.color[v] >= IntVal(0), X.color[v] < IntVal(C)]

    # array ranges: for each concrete u, 0 ≤ Select(NXT[p], u) < n
    for p in range(P):
        for u in range(n):
            v = X.nxt_arr[p][IntVal(u)]  # shorthand for Select
            cons += [v >= IntVal(0), v < IntVal(n)]

    if enforce_undirected:
        # For each (u,p), require ∃q: Select(NXT[q], v) == u, where v = Select(NXT[p], u).
        # Encode via finite case split on q (small P=6).
        for u in range(n):
            for p in range(P):
                v = X.nxt_arr[p][IntVal(u)]
                backs = [X.nxt_arr[q][v] == IntVal(u) for q in range(P)]
                cons.append(zany(backs))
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
    spec: ProblemSpec, X: Vars, observations: Sequence[PathObservation], root_idx=0
) -> List[BoolRef]:
    cons: List[BoolRef] = []
    n, P = spec.n_vertices, spec.n_ports

    for i, obs in enumerate(observations):
        L = len(obs.ports)
        assert len(obs.colors) == L + 1
        nodes = [Int(f"{obs.name}{i}_t{t}") for t in range(L + 1)]
        cons.append(nodes[0] == IntVal(root_idx))
        for t in range(L + 1):
            cons += [nodes[t] >= IntVal(0), nodes[t] < IntVal(n)]
            cons.append(_color_at_node_equals(spec, X, nodes[t], obs.colors[t]))
        for t, p_t in enumerate(obs.ports):
            cons.append(nodes[t + 1] == X.nxt_arr[p_t][nodes[t]])  # <-- single Select
    return cons


# ------------- Orbit-block uniqueness (port-preserving) -------------

Permutation = Tuple[int, ...]

# ======== scalable uniqueness (no n! orbit) ========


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
    """xs <=_lex ys (always returns BoolRef)."""
    clauses: List[BoolRef] = []
    prefix: List[BoolRef] = []
    for i in range(len(xs)):
        clauses.append(zall(prefix + [xs[i] <= ys[i]]))
        prefix.append(xs[i] == ys[i])
    return zany(clauses)


def _room_ports(spec: ProblemSpec, X: Vars, i: int) -> List[ArithRef]:
    """
    Return the 'row' describing room i's transitions across all ports, in either model:
      - matrix model: [X.nxt[i][p] for p in 0..P-1]
      - array  model: [X.nxt_arr[p][i] for p in 0..P-1]
    """
    P = spec.n_ports
    if hasattr(X, "nxt"):  # List[List[Int]] model
        return [X.nxt[i][p] for p in range(P)]
    if hasattr(X, "nxt_arr"):  # Array-per-port model
        # index arrays with concrete IntVal(i) to stay in QF_FD world
        return [X.nxt_arr[p][IntVal(i)] for p in range(P)]
    raise AttributeError("Vars has neither 'nxt' nor 'nxt_arr'")


def symmetry_breakers(spec: ProblemSpec, X: Vars) -> List[BoolRef]:
    """Lex-order rooms by (color, port-row) to cut label symmetries."""
    n = spec.n_vertices
    cons: List[BoolRef] = []
    for i in range(n - 1):
        key_i = [X.color[i]] + _room_ports(spec, X, i)
        key_j = [X.color[i + 1]] + _room_ports(spec, X, i + 1)
        cons.append(_lex_leq(key_i, key_j))
    return cons


def _block_exact_model(spec: ProblemSpec, X: Vars, m: ModelRef) -> BoolRef:
    """Block exactly this labeled assignment, including arrays via Select(...) cells."""
    n, P = spec.n_vertices, spec.n_ports
    eqs: List[BoolRef] = []
    # colors
    for v in range(n):
        val = int(m.eval(X.color[v]).as_long())
        eqs.append(X.color[v] == IntVal(val))
    # array cells (every concrete u, p)
    for u in range(n):
        for p in range(P):
            val = int(m.eval(Select(X.nxt_arr[p], IntVal(u))).as_long())
            eqs.append(Select(X.nxt_arr[p], IntVal(u)) == IntVal(val))
    return Not(zall(eqs))


def enumerate_uniqueness_with_assumptions(
    s: Solver,
    spec: ProblemSpec,
    X: Vars,
    *,
    max_models: int = 10000,
) -> Tuple[bool, Optional[ModelRef], Optional[ModelRef]]:
    n, P = spec.n_vertices, spec.n_ports

    if s.check() != sat:
        return False, None, None  # constraints inconsistent

    m0 = s.model()
    colors0, nxt0 = model_to_arrays_using_X(m0, spec, X)
    key0 = _canonical_key(colors0, nxt0)

    # Add block for m0 behind an assumption
    assumps: List[BoolRef] = []
    b0 = FreshBool("blk")
    s.add(Implies(b0, _block_exact_model(spec, X, m0)))
    assumps.append(b0)

    seen = 0
    while seen < max_models:
        if s.check(assumps) != sat:
            # exhausted all labelings in the same iso-class
            return True, m0, None

        m = s.model()
        colors, nxt = model_to_arrays_using_X(m, spec, X)
        key = _canonical_key(colors, nxt)
        if key != key0:
            # found a non-isomorphic model
            return False, m0, m

        bi = FreshBool("blk")
        s.add(Implies(bi, _block_exact_model(spec, X, m)))
        assumps.append(bi)
        seen += 1

    return True, m0, None  # hit cap; practically “unique” for your sizes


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
    s = SolverFor("QF_FD")
    s.set("threads", 6)  # per-solver thread hint
    s.set("random_seed", 13)
    X = build_variables(spec)
    # Base constraints + caller-provided extras (paths, etc.)
    s.add(base_constraints(spec, X))
    s.add(list(addl(spec, X)))

    if s.check() != sat:
        raise AssertionError("UNSAT with given constraints.")

    n, P = spec.n_vertices, spec.n_ports

    m0 = s.model()
    colors0, nxt0 = model_to_arrays(m0, n, P)
    key0 = _canonical_key(colors0, nxt0)

    # Enumerate all labelings within this iso-class, or until we find a different class
    seen = 0
    s.add(_block_exact_model(spec, X, m0))
    while seen < max_models and s.check() == sat:
        m = s.model()
        colors, nxt = model_to_arrays(m, n, P)
        key = _canonical_key(colors, nxt)
        if key != key0:
            # Found a genuinely non-isomorphic model
            return (False, m0, m)
        s.add(_block_exact_model(spec, X, m))
        seen += 1

    # No non-isomorphic model found
    return (True, m0, None)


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
    puzz,
    problem_name: str,
    n: int,
    steps_per_node: int = 18,
    root_idx: int = 0,
    max_paths: int = 6,
    threads: int = 8,
    undirected: bool = False,
    rng: random.Random | None = None,
) -> Tuple[bool, List[PathObservation], Optional[ModelRef]]:
    rng = rng or random.Random()
    puzz.select(problem_name)

    spec = ProblemSpec(n_vertices=n, n_colors=4, n_ports=6)

    # Build one solver and keep reusing it
    s = SolverFor("QF_FD")
    s.set("threads", threads)
    s.set("random_seed", 13)
    X = build_variables(spec)
    s.add(base_constraints(spec, X, enforce_undirected=undirected))
    # Optional symmetry breakers still work with arrays:
    s.add(symmetry_breakers(spec, X))

    paths: List[PathObservation] = []
    L = steps_per_node * n

    for k in range(1, max_paths + 1):
        ports = [rng.randint(0, 5) for _ in range(L)]
        ports_str = "".join(map(str, ports))
        print(f"[path {k}] ports={ports_str}")
        res = puzz.explore([ports_str])
        colors = res["results"][0]
        print(f"[path {k}] colors({len(colors)})={colors[:12]}{'...' if len(colors)>12 else ''}")
        assert len(colors) == len(ports) + 1

        obs = PathObservation(ports=ports, colors=colors, name=f"P{k}")
        paths.append(obs)

        # Add only the new path constraints
        s.add(add_path_constraints(spec, X, [obs], root_idx=root_idx))

        # Uniqueness check on the current solver using assumptions
        is_unique, rep, alt = enumerate_uniqueness_with_assumptions(s, spec, X)
        print(f"[path {k}] unique up to port-preserving iso? {is_unique}")
        if is_unique:
            print(f"✅ Unique after {k} path(s).")
            return True, paths, rep

    print(f"⚠️ Reached max_paths={max_paths} without uniqueness.")
    return False, paths, None


def model_to_arrays_using_X(
    m: ModelRef, spec: ProblemSpec, X: Vars
) -> Tuple[List[int], List[List[int]]]:
    """Read colors and nxt[u][p] from the *actual* Vars in this solver."""
    n, P = spec.n_vertices, spec.n_ports
    colors = [int(m.eval(X.color[v]).as_long()) for v in range(n)]
    # nxt[u][p] = Select(X.nxt_arr[p], u)
    nxt_u_p = [
        [int(m.eval(Select(X.nxt_arr[p], IntVal(u))).as_long()) for p in range(P)] for u in range(n)
    ]
    return colors, nxt_u_p


def model_to_arrays(
    m: ModelRef, n_vertices: int, n_ports: int
) -> Tuple[List[int], List[List[int]]]:
    colors = [int(m.eval(Int(f"c_{v}")).as_long()) for v in range(n_vertices)]
    nxt = []
    for p in range(n_ports):
        row = [
            int(m.eval(Select(Array(f"nxt_p{p}", IntSort(), IntSort()), IntVal(u))).as_long())
            for u in range(n_vertices)
        ]
        nxt.append(row)
    # We often want nxt[u][p]; transpose:
    nxt_u_p = [[nxt[p][u] for p in range(n_ports)] for u in range(n_vertices)]
    return colors, nxt_u_p


def build_guess_payload_from_model(
    m: ModelRef,
    starting_room: int,
    n_vertices: int,
    n_ports: int,
):
    colors, nxt = model_to_arrays(m, n_vertices=n_vertices, n_ports=n_ports)
    pairs = build_connections_from_nxt(nxt)  # will raise if anything can’t be paired

    connections = [
        {"from": {"room": u, "door": p}, "to": {"room": v, "door": q}} for (u, p), (v, q) in pairs
    ]
    return {"rooms": colors, "startingRoom": starting_room, "connections": connections}


# ---------- 2) Pair doors into undirected connections ----------


def build_connections_from_nxt(
    nxt: List[List[int]],
) -> List[Tuple[Tuple[int, int], Tuple[int, int]]]:
    """
    Pair *all* doors. For each door (u,p) with destination v = nxt[u][p]:
      - if v != u: pair with some free q at v with nxt[v][q] == u
      - if v == u: pair self-loop doors on u in disjoint pairs (last one with itself)

    Returns [((u,p),(v,q)), ...] covering every door exactly once.
    Raises if an inter-room edge cannot find a return door.
    """
    n, P = len(nxt), len(nxt[0])
    used = [[False] * P for _ in range(n)]
    pairs: List[Tuple[Tuple[int, int], Tuple[int, int]]] = []

    def take(u: int, p: int, v: int, q: int) -> None:
        used[u][p] = True
        used[v][q] = True
        pairs.append(((u, p), (v, q)))

    # 1) Inter-room edges first
    for u in range(n):
        for p in range(P):
            if used[u][p]:
                continue
            v = nxt[u][p]
            if v == u:
                continue  # handled in self-loop pass
            # Find a *free* return door q at v leading back to u
            q_sel: Optional[int] = None
            for q in range(P):
                if not used[v][q] and nxt[v][q] == u:
                    q_sel = q
                    break
            if q_sel is None:
                # This means your model is missing a matching door on v.
                # If that happens, the map cannot be built to API spec (undirected with door pairing).
                raise ValueError(
                    f"No return door at room {v} back to {u} for door ({u},{p}). "
                    f"Set enforce_undirected=True in base constraints, or add multiplicity equality."
                )
            take(u, p, v, q_sel)

    # 2) Self-loops (u == nxt[u][p]): pair remaining self-loop doors on each room
    for u in range(n):
        self_ports = [p for p in range(P) if not used[u][p] and nxt[u][p] == u]
        while len(self_ports) >= 2:
            p = self_ports.pop()
            q = self_ports.pop()
            take(u, p, u, q)
        if len(self_ports) == 1:
            # Allowed in this puzzle: pair a self-loop door with itself
            p = self_ports.pop()
            take(u, p, u, p)

    # 3) Sanity: every (room, door) must be used exactly once
    for u in range(n):
        for p in range(P):
            if not used[u][p]:
                raise AssertionError(f"Door {p} of room {u} left unpaired")

    return pairs


if __name__ == "__main__":

    puzz = api.API()
    n = 18
    while True:
        ok, paths, w0 = collect_until_unique(
            puzz,
            problem_name="tertius",
            n=n,
            steps_per_node=18,
            root_idx=0,
            max_paths=50,
        )
        if ok and w0 is not None:
            payload = build_guess_payload_from_model(
                w0,
                starting_room=0,
                n_vertices=n,
                n_ports=6,
            )
            print(puzz.guess(payload))

        print("\nFinal status:", "Unique ✅" if ok else "Not unique yet ❌")
        print("\n# --- Observations to reuse ---")
        for i, obs in enumerate(paths, 1):
            print(f"P{i}_ports  = {list(obs.ports)}")
            print(f"P{i}_colors = {list(obs.colors)}")
