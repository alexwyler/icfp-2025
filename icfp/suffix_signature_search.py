import json
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import icfp.api as api


@dataclass
class NodeRecord:
    node_id: int
    prefix: List[int]  # length n
    signature: List[int]  # length n*17 - 1


@dataclass
class DiscoveryResult:
    n: int
    k: int
    suffix: List[int]
    nodes: List[NodeRecord]


def _rand_route(length: int, k: int, rnd: random.Random) -> List[int]:
    return [rnd.randint(0, k - 1) for _ in range(length)]


def _join_route(route: List[int]) -> str:
    return "".join(str(x) for x in route)


def _extract_signature(full_colors: List[int], prefix_len: int, suffix_len: int) -> List[int]:
    start = prefix_len + 1
    end = prefix_len + 1 + suffix_len
    return full_colors[start:end]


def discover_nodes_with_prefix_suffix(puzz, n: int, k: int = 6) -> DiscoveryResult:
    rnd = random.Random()

    suffix_len = n * 17 - 1
    prefix_len = n

    suffix = _rand_route(suffix_len, k, rnd)

    sig_to_id: Dict[Tuple[int, ...], int] = {}
    records: List[NodeRecord] = []

    attempts = 0
    while len(sig_to_id) < n:
        attempts += 1

        prefix = _rand_route(prefix_len, k, rnd)

        route = prefix + suffix
        path_str = _join_route(route)
        res = puzz.explore([path_str])

        colors: List[int] = res["results"][0]

        signature = _extract_signature(colors, prefix_len=prefix_len, suffix_len=suffix_len)
        assert len(signature) == suffix_len

        key = tuple(signature)
        if key not in sig_to_id:
            node_id = len(sig_to_id)
            sig_to_id[key] = node_id
            records.append(NodeRecord(node_id=node_id, prefix=prefix, signature=signature))
            print(f"[{len(sig_to_id)}/{n}] node_id={node_id}")

    records.sort(key=lambda r: r.node_id)
    return DiscoveryResult(n=n, k=k, suffix=suffix, nodes=records)


if __name__ == "__main__":
    puzz = api.API()
    puzz.select("primus")

    n = 6
    result = discover_nodes_with_prefix_suffix(puzz, n=n, k=6)

    print(f"n={result.n}, k={result.k}, suffix_len={len(result.suffix)}")
    for rec in result.nodes:
        print(
            f"node_id={rec.node_id}  prefix(len={len(rec.prefix)}): {''.join(map(str, rec.prefix))}"
        )
        print(f"           signature(len={len(rec.signature)}): {rec.signature}")
