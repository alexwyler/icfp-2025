# rntz fiddling around with getting simple data

import api
import random
import json

puzz = api.API()

PUZZLE = "primus"
N = 6

def underlying_request():
    print("RUNNING REQUEST")
    puzz.select(PUZZLE)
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

def load():
    with open("data.json", "r") as f:
        return json.load(f)

def to_dusa(data, fp=None):
    path = data['path']
    result = data['result']
    assert result
    dusa_path = 'root'
    color = result[0]
    print(f"color {dusa_path} is {color}.", file=fp)
    for i, door in enumerate(path):
        color = result[i+1]
        dusa_path = f"(cons {door} {dusa_path})"
        print(f"color {dusa_path} is {color}.", file=fp)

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

def solver(data, unequal=None):
    if unequal is None:
        unequal = find_unequal(data)

    classes = [set() for _ in range(N)]

    # checks if two path ids are definitely unequal
    def is_unequal(p, q):
        if p > q: (p, q) = (q, p)
        return p != q and (p, q) in unequal

    # for each path, attempt to find a class we can assign it to.
    # if multiple classes are possible, choose randomly.
    path, result = data['path'], data['result']
    for path_id, color in enumerate(result):
        # the choices compatible with the low bits.
        choices = set(class_id for class_id in range(N)
                      if class_id & 3 == color
                      and not any(is_unequal(path_id, x) for x in classes[class_id]))
        print(f"classes: {classes}")
        print(f"path_id: {path_id}")
        print(f"color: {color}")
        print(f"choices: {choices}")
        if not choices:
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

if __name__ == "__main__":
    data = load()
