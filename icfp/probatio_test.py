import copy
import json
import random
import sys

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


def main():
    puzz = api.API()

    puzz.select('probatio')

    n = 3

    # XXX: N.B!
    # This does not always work! But it sometimes works!
    paths = [
        ''.join(str(random.randint(0, 5)) for _ in range(18*n))
    ]

    # XXX: N.B!
    # This does not always work! But it sometimes works!
    # paths = [
    #     a + b# + c
    #     for a in DIRS
    #     for b in DIRS
    #     # for c in DIRS
    # ]

    res = puzz.explore(
        paths,
    )
    print(json.dumps(res, indent=4))

    results = res['results']

    map = {k: [None] * 6 for k in (0, 1, 2)}
    for labels, path in zip(results, paths):
        for cur, next, step in zip(labels, labels[1:], path):
            map[cur][int(step)] = next

    print(map)

    if any(any(x is None for x in xs) for xs in map.values()):
        print("Nope, fucked")
        sys.exit(1)


    output = output_graph(map)

    puzz.guess(output)

    while True:
        puzz.select('probatio')
        res = puzz.guess(output)
        if res['correct']:
            break

if __name__ == "__main__":
    main()
