# rntz fiddling around with getting simple data
#
# to_dusa() is relevant for producing data to feed to dusa.
#
# solver() and topology() are an attempt to solve things myself.
# they seem to be buggy.

import api
import random
import json
import rich

puzz = api.API()

PUZZLE = "probatio"
SIZES = {
    "probatio": 3,
    "primus": 6,
}

def underlying_request(puzzle=PUZZLE):
    print("RUNNING REQUEST")
    N = SIZES[puzzle]
    puzz.select(puzzle)
    path = [random.randint(0, 5) for _ in range(18 * N)]
    path_str = "".join(str(d) for d in path)
    paths = [path_str]
    response = puzz.explore(paths)
    result = response["results"][0]

    return {
        "puzzle": PUZZLE,
        "N": N,
        "path": path,
        "path_str": path_str,
        "result": result,
        "response": response,
    }

def request():
    data = underlying_request()
    with open("data.json", "w") as f:
        json.dump(data, f)
    return data

def load(filename = "data.json"):
    with open(filename, "r") as f:
        return json.load(f)

def to_dusa(data, fp=None):
    path = data['path']
    result = data['result']
    assert result
    print(f"color 0 is {result[0]}.", file=fp)
    for i, door in enumerate(path):
        color = result[i+1]
        print(f"step {i} {i+1} is {door}.", file=fp)
        print(f"color {i+1} is {color}.", file=fp)

def find_unequal(data):
    # path[i] transitions from result[i] to result[i+1]
    path = data['path']
    result = data['result']
    uneq = [(i,j) for i,x in enumerate(result) for j,y in enumerate(result) if i < j if x != y]
    print(f"initially unequal: {len(uneq)}")
    todo = uneq
    while todo:
        next = [(i-1, j-1) for (i,j) in todo
                if i > 0 and j > 0 and path[i-1] == path[j-1]
                and (i-1,j-1) not in uneq]
        print(f" found {len(next)} more")
        uneq.extend(next)
        todo = next
    print(f"finally unequal: {len(uneq)}")
    return uneq

def is_unequal(p, q, unequal):
    if p > q: (p, q) = (q, p)
    return p != q and (p, q) in unequal

def solver(data, unequal=None):
    N = data["N"]
    if unequal is None:
        unequal = find_unequal(data)
    # for each path, attempt to find a class we can assign it to.
    # if multiple classes are possible, choose randomly.
    path, result = data['path'], data['result']
    classes = [set() for _ in range(N)]
    for path_id, color in enumerate(result):
        # the choices compatible with the low bits.
        choices = set(class_id for class_id in range(N)
                      if class_id & 3 == color
                      and not any(is_unequal(path_id, x, unequal) for x in classes[class_id]))
        print(f"classes: {classes}")
        print(f"path_id: {path_id}")
        print(f"color: {color}")
        print(f"choices: {choices}")
        if not choices:
            # Ideally we'd do backjumping here. But instead we just abort the
            # whole search and start over.
            print("CONFLICT")
            return None
        choice = list(choices)[random.randint(0, len(choices)-1)]
        print(f"choice: {choice}")
        print()
        classes[choice].add(path_id)
    return classes

def solver_loop(data):
    soln = None
    unequal = find_unequal(data)
    while soln is None:
        soln = solver(data, unequal)
    return soln

def sanity_check(data, classes, unequal=None):
    if unequal is None: unequal = find_unequal(data)
    for clsno, cls in enumerate(classes):
        cls = list(cls)
        for i, x in enumerate(cls):
            for y in cls[i+1:]:
                if is_unequal(x, y, unequal):
                    print(f"CLASS {clsno} FAILURE: {x} ≠ {y}")
                    assert False

def topology(data, classes):
    path, result = data['path'], data['result']
    # map path ids to node ids
    path_to_node = {p: i for i, paths in enumerate(classes) for p in paths}
    # maps (node_id, door) to node_id
    # node_id ∈ [0..n-1]
    outs = dict()
    # a path_id is an index into `result`.
    for node_id, path_ids in enumerate(classes):
        for i in path_ids:
            assert node_id & 3 == result[i]
            # look for the path we took _out_ of this room.
            if i >= len(path): continue
            door = path[i]
            succ = path_to_node[i+1] # the class of the next room
            print(f"{node_id} -{door}-> {succ}  because  path[{i}] = {door}")
            if (node_id, door) in outs:
                expect = outs[(node_id, door)]
                if succ != expect:
                    print(f"node_id: {node_id}")
                    print(f"i: {i}")
                    print(f"door: {door}")
                    print(f"succ: {succ}")
                    print(f"expect: {expect}")
                assert succ == expect
            outs[(node_id, door)] = succ
    return outs

if __name__ == "__main__":
    data = load()
