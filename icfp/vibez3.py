from __future__ import annotations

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

# ------------- z3 helpers to keep Pylance happy -------------


def zall(xs: Sequence[BoolRef]) -> BoolRef:
    """AND that always returns a BoolRef (never Python bool / Probe)."""
    return cast(BoolRef, And(xs[0], *xs[1:]) if xs else BoolVal(True))


def zany(xs: Sequence[BoolRef]) -> BoolRef:
    """OR that always returns a BoolRef (never Python bool / Probe)."""
    return cast(BoolRef, Or(xs[0], *xs[1:]) if xs else BoolVal(False))


# ------------- Base model (K6, 4 colors, ports 0..5) -------------


@dataclass(frozen=True)
class ProblemSpec:
    n_vertices: int = 6
    n_colors: int = 4  # 0..3
    n_ports: int = 6  # 0..5; each node uses 5 of them


@dataclass
class Vars:
    color: List[ArithRef]  # color[v]
    port: List[List[Optional[ArithRef]]]  # port[u][v] for u!=v, None on diag
    # convenience callable injected by attach_helpers()
    # def color_var_of(self, node_var: ArithRef, color_val: int) -> BoolRef: ...


def build_variables(spec: ProblemSpec) -> Vars:
    n = spec.n_vertices
    color: List[ArithRef] = [Int(f"c_{v}") for v in range(n)]
    port: List[List[Optional[ArithRef]]] = [
        [None if u == v else Int(f"p_{u}_{v}") for v in range(n)] for u in range(n)
    ]
    return Vars(color=color, port=port)


def base_constraints(spec: ProblemSpec, X: Vars) -> List[BoolRef]:
    cons: List[BoolRef] = []
    n, C, P = spec.n_vertices, spec.n_colors, spec.n_ports

    # color domains
    for v in range(n):
        cons += [X.color[v] >= IntVal(0), X.color[v] < IntVal(C)]

    # port domains + per-node all-different over the 5 incident edges
    for u in range(n):
        row: List[ArithRef] = []
        for v in range(n):
            if u == v:
                continue
            p = X.port[u][v]
            assert p is not None
            cons += [p >= IntVal(0), p < IntVal(P)]
            row.append(p)
        cons.append(Distinct(row))
    return cons


# ------------- Path observations -------------


@dataclass(frozen=True)
class PathObservation:
    ports: Sequence[int]  # length L (0..5), taken from the current node each step
    colors: Sequence[int]  # length L (arrival colors 0..3)
    name: str = "obs"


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


def add_path_constraints(
    spec: ProblemSpec,
    X: Vars,
    observations: Sequence[PathObservation],
    root_idx: int = 0,
) -> List[BoolRef]:
    cons: List[BoolRef] = []
    n = spec.n_vertices

    for i, obs in enumerate(observations):
        L = len(obs.ports)
        assert L == len(obs.colors), "We use arrival-only colors (len(colors) == len(ports))."
        nodes: List[ArithRef] = [Int(f"{obs.name}{i}_t{t}") for t in range(L + 1)]
        cons.append(nodes[0] == IntVal(root_idx))
        for t in range(L + 1):
            cons += [nodes[t] >= IntVal(0), nodes[t] < IntVal(n)]
        # transitions
        for t, p_t in enumerate(obs.ports):
            assert 0 <= p_t < spec.n_ports
            per_u: List[BoolRef] = []
            for u in range(n):
                choices: List[BoolRef] = []
                for v in range(n):
                    if v == u:
                        continue
                    pv = X.port[u][v]
                    assert pv is not None
                    choices.append(zall([pv == IntVal(p_t), nodes[t + 1] == IntVal(v)]))
                per_u.append(zall([nodes[t] == IntVal(u), zany(choices)]))
            cons.append(zany(per_u))
            # color match at arrival
            c = obs.colors[t]
            cons.append(_color_at_node_equals(spec, X, nodes[t + 1], c))
    return cons


# ------------- Orbit-block uniqueness (port-preserving) -------------

Permutation = Tuple[int, ...]


def all_vertex_permutations(n: int) -> List[Permutation]:
    return list(permutations(range(n)))


def orbit_block_clause(
    spec: ProblemSpec, X: Vars, m: ModelRef, perms: Sequence[Permutation]
) -> BoolRef:
    n = spec.n_vertices
    eqs: List[BoolRef] = []
    for pi in perms:
        eq_colors: List[BoolRef] = [
            X.color[pi[v]] == IntVal(int(m[X.color[v]].as_long())) for v in range(n)
        ]
        eq_ports: List[BoolRef] = []
        for u in range(n):
            for v in range(n):
                if u == v:
                    continue
                lhs = X.port[pi[u]][pi[v]]
                rhs = IntVal(int(m[X.port[u][v]].as_long()))
                eq_ports.append(lhs == rhs)
        eqs.append(zall(eq_colors + eq_ports))
    return Not(zany(eqs))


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


def unique_up_to_port_iso(
    spec: ProblemSpec,
    addl: ExtraConstraints,
    perms: Optional[Sequence[Permutation]] = None,
) -> Tuple[bool, ModelRef, Optional[ModelRef]]:
    m0, s, X = solve_one(spec, addl)
    perms = perms or all_vertex_permutations(spec.n_vertices)
    s.add(orbit_block_clause(spec, X, m0, perms))
    if s.check() != sat:
        return True, m0, None
    return False, m0, s.model()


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

if __name__ == "__main__":
    spec = ProblemSpec()

    # Try random graphs / paths until uniqueness holds
    # (Deterministic by seeds below; tweak seeds to get a different instance.)
    gt = random_graph(seed=42)
    ports1 = schedule_covering_path(gt, length=36, root=0, seed=101)
    colors1 = colors_for_path(gt, ports1, root=0)

    # A second independent 36-step path usually makes uniqueness rock-solid
    ports2 = schedule_covering_path(gt, length=36, root=0, seed=202)
    colors2 = colors_for_path(gt, ports2, root=0)

    paths = [
        PathObservation(ports=ports1, colors=colors1, name="A"),
        PathObservation(ports=ports2, colors=colors2, name="B"),
    ]

    def addl(spec: ProblemSpec, X: Vars) -> Iterable[BoolRef]:
        return add_path_constraints(spec, X, paths, root_idx=0)

    is_unique, w0, w1 = unique_up_to_port_iso(spec, addl=addl)
    print("Unique up to port-preserving iso? ", is_unique)
    if not is_unique:
        print("Not unique yet — try changing the seeds or add a third 36-step path.")

    # Print the instance so you can paste it elsewhere
    print("\n# --- Ground truth graph ---")
    print("colors =", gt.colors)
    print("port_uv (neighbor -> port index, None on diagonal):")
    for u in range(6):
        print(f"u={u}:", gt.port_uv[u])

    print("\n# --- Observations ---")
    print("A_ports =", list(ports1))
    print("A_colors =", list(colors1))
    print("B_ports =", list(ports2))
    print("B_colors =", list(colors2))
