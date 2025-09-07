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
            try:
                ridx = map2[to].index(from_)
            except ValueError as e:
                # breakpoint()
                raise Nope(f"what the fuck: {e}")
                raise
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

    return output_map


class Nope(Exception):
    pass


K = 6


problems = [
    {
        3: 'probatio',
        6: 'primus',
        12: 'secundus',
        18: 'tertius',
        24: 'quartus',
        30: 'quintus',
    },
    {
        12: 'aleph',
        24: 'beth',
        36: 'gimel',
        48: 'daleth',
        60: 'he',
    },
    {
        18: 'vau',
        36: 'zain',
        54: 'hhet',
        72: 'teth',
        90: 'iod',
    }
]

def go(prob, N, cutoff):
    puzz = api.API()

    puzz.select(problems[prob][N])

    # XXX: N.B!
    # This does not always work! But it sometimes works!
    # NS = 18*N - 12
    NS = 4 * N - 3

    NUM_SUFFIXES = 1

    suffixes = [
        ''.join(str(random.randint(0, 5)) for _ in range(NS))
        for _ in range(NUM_SUFFIXES)
    ]
    PREFIX_OFFSET = 1
    prefixes = [
        '[3]',
    ]
    if NUM_SUFFIXES >= 2:
        prefixes.append('')
    if NUM_SUFFIXES == 3:
        prefixes.append('[2]')

    rich.print(suffixes)

    def add_suffixes(bases):
        bases.sort(key=lambda x: len(x))
        return [p + x + s for x in bases for p, s in zip(prefixes, suffixes)]

    keys = set()

    path_to_key = {}
    key_to_label = {}
    key_adjacency = {}
    key_to_path = {}

    def process(results, bases, full_paths):
        for i, path in enumerate(bases):
            labels_n = [
                results[i * NUM_SUFFIXES + j] for j in range(NUM_SUFFIXES)
            ]
            labels1 = labels_n[0]

            key = ''.join(''.join(str(x) for x in l[-NS-1:]) for l in labels_n)
            print('path:', path, key)

            keys.add(key)

            label = labels1[len(path) + PREFIX_OFFSET]
            print(repr(path), repr(full_paths[i * NUM_SUFFIXES]))
            print(len(path), NS, len(full_paths[i * NUM_SUFFIXES]))
            # assert len(path) + NS == len(full_paths[i * NUM_SUFFIXES])
            path_to_key[path] = key
            key_to_path[key] = path
            if key in key_to_label:
                assert label == int(key[0]), (label, int(key[0]))
                assert label == key_to_label[key]
                if label != key_to_label[key]:
                    raise Nope(f'{label} != {key_to_label[key]}')
            key_to_label[key] = label

            if len(path) > 1 and (prefix := path[:-1]) in path_to_key:
                prefix_key = path_to_key[prefix]
                if prefix_key not in key_adjacency:
                    key_adjacency[prefix_key] = [None] * K
                key_adjacency[prefix_key][int(path[-1])] = key


    seen = set()

    checked_keys = set()

    rq = -1
    i = 0
    while len(checked_keys) < N:
        print()
        print(f"HAVE {len(keys)} keys!!")
        i += 1
        tries = 4 if i == 1 else 3
        if i*tries > 100 and len(keys) < N:
            raise Nope("too many tries")

        unchecked = keys - checked_keys
        if unchecked:
            roots = {key_to_path[k] for k in unchecked}
            bases = {
                a + b
                for a in roots
                for b in DIRS
            }

            checked_keys |= unchecked
        else:
            bases = {
                ''.join(
                    str(random.randint(0, 5))
                    for _ in range(random.randint(1, N//2))
                )
                for _ in range(tries)
            }
            if i == 1:
                bases |= {''}

        bases -= seen

        rich.print(bases)
        rich.print(len(bases))

        seen |= set(bases)
        bases = list(bases)
        full_paths = add_suffixes(bases)
        if any(len(x) > 6*N for x in full_paths):
            raise Nope("path too long")

        res = puzz.explore(full_paths)
        results = res['results']
        rq = res['queryCount']
        if rq > cutoff:
            raise Nope(f"over cutoff {rq}")

        process(results, bases, full_paths)


    print(len(keys))
    if len(keys) != N:
        raise Nope(f'only got {len(keys)}')

    if len(key_adjacency) != N:
        rich.print(key_adjacency)
        raise Nope(f'key_adjacency only got {len(key_adjacency)}')

    skeys = sorted(keys)
    key_to_idx = {v: k for k, v in enumerate(skeys)}
    adj = {
        key_to_idx[k]: [key_to_idx[v] for v in vs]
        for k, vs in key_adjacency.items()
    }
    rooms = [key_to_label[k] for k in skeys]
    starting = key_to_idx[path_to_key['']]
    rooms[starting] = 0 # OVERRIDE

    rich.print(adj)
    output = output_graph(adj, rooms, starting)

    nres = puzz.guess(output)
    print("WOOOP?", res['queryCount'], nres['correct'])
    # if not nres['correct']:
    #     raise Nope("wrong!!")


def main():
    prob = int(sys.argv[1])
    N = int(sys.argv[2])
    cutoff = float('inf')
    if len(sys.argv) > 3:
        cutoff = int(sys.argv[3])

    i = 1
    while True:
        print("ATTEMPT", i)
        try:
            go(prob, N, cutoff)
        except Nope as e:
            print("FAILURE!!!", e)
        else:
            break

        i += 1

if __name__ == "__main__":
    main()
