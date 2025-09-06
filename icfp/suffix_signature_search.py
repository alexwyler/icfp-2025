import base64
import copy
import hashlib
import json
import random
from dataclasses import dataclass
from re import L
from typing import Dict, List, Optional, Tuple

import icfp.api as api


@dataclass
class DiscoveryResult:
    n: int
    k: int
    suffix: List[int]
    root_id: int
    nodes: List[Tuple[int, int, List[int], List[int], int]]


def _rand_route(length: int, k: int, rnd: random.Random) -> List[int]:
    if length <= 0:
        return []
    if length <= k:
        return rnd.sample(range(k), length)

    out: List[int] = []
    last = None
    while len(out) < length:
        block = list(range(k))
        rnd.shuffle(block)
        if last is not None and block and block[0] == last:
            for i in range(1, k):
                if block[i] != last:
                    block[0], block[i] = block[i], block[0]
                    break
        take = min(k, length - len(out))
        out.extend(block[:take])
        last = out[-1]
    return out


def _join_route(route: List[int]) -> str:
    return "".join(str(x) for x in route)


def _extract_signature(full_colors: List[int], suffix_len: int) -> Tuple[List[int], int]:
    if suffix_len <= 0:
        return ([], 0)
    if len(full_colors) < suffix_len:
        raise ValueError(f"need at least {suffix_len} colors, got {len(full_colors)}")
    suffix_colors = full_colors[len(full_colors) - suffix_len :]
    print(
        f"suffix_length={suffix_len}, suffix_colors={suffix_colors}, suffix_sig={int("".join(f"{b:02b}" for b in suffix_colors), 2)}"
    )
    return (
        suffix_colors,
        int("".join(f"{b:02b}" for b in suffix_colors), 2),
    )


def hash_int_to_base64(n: int) -> str:
    n_bytes = n.to_bytes((n.bit_length() + 7) // 8, byteorder="big")

    digest = hashlib.sha1(n_bytes).digest()

    return base64.b64encode(digest).decode("ascii")


def discover_nodes_with_prefix_suffix(
    puzz, puzzle_name: str, n: int, prefix_length: int, suffix_length: int, k: int = 6
) -> DiscoveryResult:
    rnd = random.Random()

    suffix_len = suffix_length
    prefix_len = prefix_length

    while True:

        puzz.select(puzzle_name)

        suffix = _rand_route(suffix_len, k, rnd)

        root_colors = puzz.explore([_join_route(suffix)])["results"][0]
        root_suffix_response, root_signature = _extract_signature(
            root_colors, suffix_len=suffix_len
        )
        root_color = root_colors[0]

        sig_to_id: Dict[int, int] = {}
        records: List[Tuple[int, int, List[int], List[int], int]] = []

        root_id: Optional[int] = None
        attempts = 0

        while len(sig_to_id) < n and attempts < (n * 20):
            attempts += 1

            prefix = _rand_route(prefix_len, k, rnd)
            route = prefix + suffix
            colors: List[int] = puzz.explore([_join_route(route)])["results"][0]

            node_color = colors[len(prefix)]

            suffix_response, signature = _extract_signature(colors, suffix_len=suffix_len)
            print(
                f"prefix={prefix}, suffix_response={suffix_response}, signature={hash_int_to_base64(signature)[:8]}"
            )

            if signature not in sig_to_id:
                node_id = len(sig_to_id)
                sig_to_id[signature] = node_id
                # record: (node_id, color_at_node, prefix, suffix_response, signature)
                records.append((node_id, node_color, prefix, suffix_response, signature))
                print(f"[{len(sig_to_id)}/{n}] node_id={node_id}")

                if signature == root_signature:
                    root_id = node_id

        if len(sig_to_id) >= n:
            # If we didn't encounter the root during discovery, add it explicitly
            if root_id is None:
                if root_signature in sig_to_id:
                    root_id = sig_to_id[root_signature]
                else:
                    node_id = len(sig_to_id)
                    sig_to_id[root_signature] = node_id
                    records.append((node_id, root_color, [], root_suffix_response, root_signature))
                    root_id = node_id
                    print(f"[{len(sig_to_id)}/{n}] (added root) node_id={node_id}")

            return DiscoveryResult(n=n, k=k, suffix=suffix, root_id=root_id, nodes=records)


def _explore_colors(puzz, route: List[int]) -> List[int]:
    res = puzz.explore([_join_route(route)])
    return res["results"][0]


def door_signature_map(
    puzz: api.API, disc: DiscoveryResult
) -> Dict[int, Tuple[int, Dict[int, Dict[str, object]]]]:
    n, k, suffix = disc.n, disc.k, disc.suffix
    suffix_len = len(suffix)

    sig_to_id: Dict[int, int] = {rec[4]: rec[0] for rec in disc.nodes}

    out: Dict[int, Tuple[int, Dict[int, Dict[str, object]]]] = {}
    batch_paths: List[str] = []
    batch_keys: List[Tuple[int, int]] = []

    for rec in disc.nodes:
        u = rec[0]
        color = rec[1]
        uprefix = rec[2]
        out[u] = (color, {})

        for d in range(k):
            path = _join_route(uprefix + [d] + suffix)
            batch_paths.append(path)
            batch_keys.append((u, d))

    res = puzz.explore(batch_paths)
    results: List[List[int]] = res["results"]
    if len(results) != len(batch_keys):
        raise RuntimeError(f"explore returned {len(results)} results for {len(batch_keys)} paths")

    for (u, d), colors in zip(batch_keys, results):
        suffix_response, sig = _extract_signature(colors, suffix_len)
        try:
            v = sig_to_id[sig]
        except KeyError:
            raise RuntimeError(
                f"No discovered node for signature {hash_int_to_base64(sig)} (u={u}, d={d})"
            )
        out[u][1][d] = {"signature": hash_int_to_base64(sig), "node_id": v}

    return out


def guess_from_out_strict(
    out: Dict[int, Tuple[int, Dict[int, Dict[str, object]]]],
    starting_room: int = 0,
) -> dict:
    rooms: List[int] = [0] * (max(out) + 1 if out else 0)
    for u, (color_u, _) in out.items():
        if not isinstance(color_u, int):
            raise TypeError(f"color for node {u} is not int: {color_u!r}")
        rooms[u] = color_u

    connections: List[dict] = []
    used: set[Tuple[int, int]] = set()

    for u in sorted(out):
        _color_u, doors_u = out[u]
        for d in sorted(doors_u):
            if (u, d) in used:
                continue
            info_ud = doors_u[d]
            v_obj = info_ud.get("node_id")
            if not isinstance(v_obj, int):
                raise TypeError(f"node_id for (u={u}, d={d}) is not int: {v_obj!r}")
            v = v_obj

            doors_v = out.get(v, (0, {}))[1]
            e = None
            for ee in sorted(doors_v):
                if (v, ee) in used:
                    continue
                back_obj = doors_v[ee].get("node_id")
                if isinstance(back_obj, int) and back_obj == u:
                    e = ee
                    break
            if e is None:
                continue

            connections.append(
                {
                    "from": {"room": u, "door": d},
                    "to": {"room": v, "door": e},
                }
            )
            used.add((u, d))
            used.add((v, e))

    return {"rooms": rooms, "startingRoom": starting_room, "connections": connections}


if __name__ == "__main__":
    puzz = api.API()
    n = 3
    prefix_length = (n * 4) // 3
    result = discover_nodes_with_prefix_suffix(
        puzz,
        "primus",
        n=n,
        prefix_length=prefix_length,
        suffix_length=(n * 18 - 1 - (prefix_length)),
        k=6,
    )

    print(f"n={result.n}, k={result.k}, suffix_len={len(result.suffix)}")
    for rec in result.nodes:
        print(
            f"record={rec} node_id={rec[0]}  prefix(len={len(rec[2])}): {''.join(map(str, rec[2]))}"
        )
        print(f"           suffix_response={rec[3]}")
        print(f"           signature={hash_int_to_base64(rec[4])}")

    mapping = door_signature_map(puzz, result)

    print(f"{guess_from_out_strict(mapping, starting_room=result.root_id)}")
    print(puzz.guess(guess_from_out_strict(mapping, starting_room=result.root_id)))

    # print(json.dumps(mapping, indent=2))
