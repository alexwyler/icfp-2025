import copy
import json
import random
import sys

import rich

from . import api

DIRS = '012345'

def output_graph(map):
    all_conns = []

    map2 = copy.deepcopy(map)
    for from_, conns in map2.items():
        for idx, to in enumerate(conns):
            if to is None:
                continue
            ridx = map2[to].index(from_)
            # null out the reverse connection so that we don't try to
            # process it on that side and also so we can keep track
            # of door assignments
            map2[to][ridx] = None
            # ... null out forward connection for cleanliness
            map2[from_][idx] = None
            all_conns.append(((from_, idx), (to, ridx)))

    output_map = dict(
        rooms=[0, 1, 2],  # XXX
        startingRoom=0,
        connections=[
            {
                # stupid from is a keyword
                'from': dict(room=r0, door=r1),
                'to': dict(room=r2, door=r3),
            }
            for (r0, r1), (r2, r3)
            in all_conns
        ]
    )

    print(all_conns)
    return output_map


K = 6

def main2():
    puzz = api.API()

    puzz.select('primus')
    N = 6

    # XXX: N.B!
    # This does not always work! But it sometimes works!
    paths = [
        # ''.join(str(random.randint(0, 5)) for _ in range(18*n))
    ]

    # XXX: N.B!
    # This does not always work! But it sometimes works!
    paths = [
        a + b + c # + d
        for a in DIRS
        for b in DIRS
        for c in DIRS
        # for d in DIRS
    ]

    res = puzz.explore(
        paths,
    )
    print(json.dumps(res, indent=4))

    results = res['results']

    # room0_id = results[0][0]
    # room0_key = tuple(r[1] for r in results[::K*K])
    # key = (room0_id, room0_key)
    # print(key)
    keys = set()

    nobes = {}
    for labels, path in zip(results, paths):
        for i, (cur, next, step) in enumerate(zip(labels, labels[1:], path)):
            prefix = path[:i]
            print(prefix, cur, next, step)

            if prefix not in nobes:
                nobes[prefix] = (cur, [None] * K)
            nobes[prefix][1][int(step)] = next

            # map[cur][int(step)] = next

    nobes = {k: (v1, tuple(v2)) for k, (v1, v2) in nobes.items()}
    rich.print(nobes)

    keys = set(nobes.values())
    print(len(keys))
    assert len(keys) == N

    ids_to_rooms = sorted(keys, key=lambda x: x != nobes[''])
    rooms_to_ids = {v: k for k, v in enumerate(ids_to_rooms)}
    rich.print(rooms_to_ids)

    all_colors = sorted(v[0] for v in ids_to_rooms)
    print(all_colors)
    assert all_colors == sorted(i & 3 for i in range(N))

    groups = {i: () for i in range(4)}
    for color, outs in ids_to_rooms:
        groups[color] += (outs,)

    rich.print(groups)

    map = {k: [None] * K for k in range(N)}
    for labels, path in zip(results, paths):
        for cur, next, step in zip(labels, labels[1:], path):
            map[cur][int(step)] = next

    # # for k in range(0, len(results), K):
    # #     part = results[k:k+K]
    # #     room_id = part[0][1]
    # #     assert room_id == part[1][1]
    # #     room_key = tuple(r[2] for r in part)
    # #     key = (room_id, room_key)
    # #     print(key)
    # #     keys.add(key)
    # for k in range(0, len(results), K):
    #     part = results[k:k+K]
    #     room_id = part[0][1]
    #     assert room_id == part[1][1]
    #     room_key = tuple(r[2] for r in part)
    #     key = (room_id, room_key)
    #     print(key)
    #     keys.add(key)

    return
    map = {k: [None] * 6 for k in (0, 1, 2)}
    for labels, path in zip(results, paths):
        for cur, next, step in zip(labels, labels[1:], path):
            map[cur][int(step)] = next

    print(map)

    assert not any(any(x is None for x in xs) for xs in map.values())

    output = output_graph(map)

    puzz.guess(output)


def ok(k1, k2):
    return all(
        x1 is None or x2 is None or x1 == x2
        for x1, x2 in zip(k1[0], k2[0])
    )

def merge(k1, k2):
    assert ok(k1, k2)
    return (
        tuple(a1 if a1 is not None else a2 for a1, a2 in zip(k1[0], k2[0])),
        k1[1] | k2[1],
    )


def partition(outs, n):
    todo = list(outs)
    buckets = [[] for _ in range(n)]
    merged = [((None,) * K, frozenset()) for _ in range(n)]

    buckets[0].append(todo[0])
    merged[0] = todo[0]

    def backtrack(i) -> bool:
        if i >= len(todo):
            # return True
            # yield copy.deepcopy(buckets), tuple(merged)
            print("!!", tuple(merged))
            yield buckets, tuple(merged)
            return
        el = todo[i]
        for j, bucket in enumerate(buckets):
            old = merged[j]
            # if all(ok(el, b) for b in bucket):
            if ok(el, old):
                bucket.append(el)
                merged[j] = merge(old, el)
                yield from backtrack(i+1)
                # if backtrack(i+1):
                #     return True
                bucket.pop()
                merged[j] = old
        return False

    # assert backtrack(1) == True
    # return buckets, merged
    yield from backtrack(1)


def main():
    puzz = api.API()

    puzz.select('primus')
    N = 6
    # puzz.select('secundus')
    # N = 12

    # XXX: N.B!
    # This does not always work! But it sometimes works!
    paths = [
        ''.join(str(random.randint(0, 5)) for _ in range(18*N))
        for _ in range(2)
    ]

    # # XXX: N.B!
    # # This does not always work! But it sometimes works!
    # paths = [
    #     a + b + c # + d
    #     for a in DIRS
    #     for b in DIRS
    #     for c in DIRS
    #     # for d in DIRS
    # ]

    res = puzz.explore(
        paths,
    )
    print(json.dumps(res, indent=4))

    results = res['results']

    room0_id = results[0][0]
    # room0_key = tuple(r[1] for r in results[::K*K])
    # key = (room0_id, room0_key)
    # print(key)
    keys = set()

    color_opts = [set() for _ in range(4)]
    nobes = {}
    for labels, path in zip(results, paths):
        prev = None
        for i, (cur, next, sstep) in enumerate(zip(labels, labels[1:], path)):
            prefix = path[:i]
            step = int(sstep)
            print(prefix, cur, next, step)

            if prefix not in nobes:
                nobes[prefix] = (cur, [None] * K)
            nobes[prefix][1][int(step)] = next

            key = tuple(next if i == step else None for i in range(K))
            # XXX: prev
            color_opts[cur].add(
                (key, frozenset([prev]) if prev is not None else frozenset())
            )

            prev = step

            # map[cur][int(step)] = next

    # nobes = {k: (v1, tuple(v2)) for k, (v1, v2) in nobes.items()}
    rich.print(color_opts)

    # [(buckets, merged)] = partition(color_opts[0], n=2)
    asdf = list(partition(color_opts[0], n=2))
    print(len(asdf))
    unique_merged = {k for _, k in asdf}
    # rich.print(unique_merged)
    unique_merged2 = {tuple(k1[0] for k1 in k) for k in unique_merged}
    print("UNIQUE", len(unique_merged), len(unique_merged2))
    rich.print(unique_merged2)

    buckets, merged = asdf[0]
    print("BUCKETS:")
    rich.print(buckets)
    print("MERGED:")
    rich.print(merged)

    # keys = set(nobes.values())
    # print(len(keys))
    # assert len(keys) == N

    # ids_to_rooms = sorted(keys, key=lambda x: x != nobes[''])
    # rooms_to_ids = {v: k for k, v in enumerate(ids_to_rooms)}
    # rich.print(rooms_to_ids)

    # all_colors = sorted(v[0] for v in ids_to_rooms)
    # print(all_colors)
    # assert all_colors == sorted(i & 3 for i in range(N))

    # groups = {i: () for i in range(4)}
    # for color, outs in ids_to_rooms:
    #     groups[color] += (outs,)

    # rich.print(groups)

    # map = {k: [None] * K for k in range(N)}
    # for labels, path in zip(results, paths):
    #     for cur, next, step in zip(labels, labels[1:], path):
    #         map[cur][int(step)] = next

    # # for k in range(0, len(results), K):
    # #     part = results[k:k+K]
    # #     room_id = part[0][1]
    # #     assert room_id == part[1][1]
    # #     room_key = tuple(r[2] for r in part)
    # #     key = (room_id, room_key)
    # #     print(key)
    # #     keys.add(key)
    # for k in range(0, len(results), K):
    #     part = results[k:k+K]
    #     room_id = part[0][1]
    #     assert room_id == part[1][1]
    #     room_key = tuple(r[2] for r in part)
    #     key = (room_id, room_key)
    #     print(key)
    #     keys.add(key)

    return
    map = {k: [None] * 6 for k in (0, 1, 2)}
    for labels, path in zip(results, paths):
        for cur, next, step in zip(labels, labels[1:], path):
            map[cur][int(step)] = next

    print(map)

    assert not any(any(x is None for x in xs) for xs in map.values())

    output = output_graph(map)

    puzz.guess(output)


if __name__ == "__main__":
    main()
