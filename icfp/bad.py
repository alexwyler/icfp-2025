import copy
import json
import random
import sys

import rich

from . import api

DIRS = '012345'

def output_graph(map, rooms, starting):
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
        rooms=[rooms[i] for i in range(len(rooms))],
        startingRoom=starting,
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


class Nope(Exception):
    pass


K = 6

problems = {
    3: 'probatio',
    6: 'primus',
    12: 'secundus',
    18: 'tertius',
    24: 'quartus',
    30: 'quintus',
}

def go(N=12):
    puzz = api.API()

    puzz.select(problems[N])

    # XXX: N.B!
    # This does not always work! But it sometimes works!
    # NS = 18*N - 12
    NS = 17 * N - 1

    NUM_SUFFIXES = 2

    suffixes = [
        ''.join(str(random.randint(0, 5)) for _ in range(NS))
        for _ in range(NUM_SUFFIXES)
    ]
    rich.print(suffixes)

    core_bases = [
        a + b
        for a in DIRS
        for b in DIRS
    ] + [
        a
        for a in DIRS
    ] + ['']
    TRIES = N * 8

    core_bases = sorted({
        ''.join(str(random.randint(0, 5)) for _ in range(random.randint(1, N//2)))
        for _ in range(TRIES)
    })
    rich.print(core_bases)
    rich.print(len(core_bases))

    bases = [
        a + b
        for a in core_bases
        for b in DIRS
    ] + ['']
    bases.sort(key=lambda x: len(x))
    paths = [x + s for x in bases for s in suffixes]

    res = puzz.explore(
        paths,
    )

    results = res['results']

    assert all(x[0] == results[0][0] for x in results)

    keys = set()

    path_to_key = {}
    key_to_label = {}
    key_adjacency = {}

    for i, path in enumerate(bases):
        labels_n = [results[i * NUM_SUFFIXES + j] for j in range(NUM_SUFFIXES)]
        labels1 = labels_n[0]
        # labels1 = results[i * 2]
        # labels2 = results[i * 2 + 1]

        key = ''.join(''.join(str(x) for x in l[-NS:]) for l in labels_n)
        print('path:', path, key)

        keys.add(key)

        label = labels1[len(path)]
        print(label)
        # assert label == labels2[len(path)]
        path_to_key[path] = key
        # if key in key_to_label:
        #     if label != key_to_label[key]:
        #         raise Nope(f'{label} != {key_to_label[key]}')
        key_to_label[key] = label

        if len(path) > 1 and (prefix := path[:-1]) in path_to_key:
            prefix_key = path_to_key[prefix]
            if prefix_key not in key_adjacency:
                key_adjacency[prefix_key] = [None] * K
            key_adjacency[prefix_key][int(path[-1])] = key

    print(len(keys))
    if len(keys) != N:
        raise Nope(f'only got {len(keys)}')

    if len(key_adjacency) != N:
        raise Nope(f'key_adjacency only got {len(key_adjacency)}')

    skeys = sorted(keys)
    key_to_idx = {v: k for k, v in enumerate(skeys)}
    adj = {
        key_to_idx[k]: [key_to_idx[v] for v in vs]
        for k, vs in key_adjacency.items()
    }
    rooms = [key_to_label[k] for k in skeys]
    starting = key_to_idx[path_to_key['']]

    rich.print(adj)
    output = output_graph(adj, rooms, starting)

    puzz.guess(output)
    print("WOOOP?", res['queryCount'])


def main():
    N = 6
    if len(sys.argv) > 1:
        N = int(sys.argv[1])

    i = 1
    while True:
        print("ATTEMPT", i)
        try:
            go(N)
        except Nope as e:
            print("FAILURE!!!", e)
        else:
            break

        i += 1

if __name__ == "__main__":
    main()
