import sys

import icfp.api as api

client: api.API = api.API()


def register():
    return client.register("Highlanders", "python", "alex.s.wyler@gmail.com")


if __name__ == "__main__":
    # print(register())

    print(f"{client.select(api.TEST_PROBLEM)}")
    sys.exit(0)
