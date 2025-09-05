import copy
import json

from . import api

DIRS = '012345'

def output_graph(map):
    all_conns = set()

    map2 = copy.deepcopy(map)
    for from_, conns in map2.items():
        for idx, to in enumerate(conns):
            if to is None:
                continue
            ridx = map2[to].index(from_)
            map2[to][ridx] = None
            all_conns.add(((from_, idx), (to, ridx)))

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
    # paths = [
    #     '012345' * (18//6) * n,
    #     '123450' * (18//6) * n,
    #     '234501' * (18//6) * n,
    #     '345012' * (18//6) * n,
    #     '543210' * (18//6) * n,
    #     '432105' * (18//6) * n,
    #     '555555' * (18//6) * n,
    # ]

    # XXX: N.B!
    # This does not always work! But it sometimes works!
    paths = [
        a + b# + c
        for a in DIRS
        for b in DIRS
        # for c in DIRS
    ]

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
    print(map[1][5])

    output = output_graph(map)

    puzz.guess(output)


if __name__ == "__main__":
    main()
