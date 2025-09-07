import json
from typing import Any, Dict, List, Optional

import requests

DEFAULT_BASE = "https://31pwr5t6ij.execute-api.eu-west-2.amazonaws.com/"
DEFAULT_TEAM_ID = "alex.s.wyler@gmail.com 3ionT2bFqqWQdwJoXJkf9Q"
TEST_PROBLEM = "probatio"


class API:

    def __init__(self, team_id: str = DEFAULT_TEAM_ID, base_url: str = DEFAULT_BASE):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.team_id = team_id

    def _post(self, path: str, body: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = {"Content-Type": "application/json"}
        print(f"POST {url} {json.dumps(body)}")
        resp = self.session.post(url, headers=headers, data=json.dumps(body))
        print(f"{resp} {resp.text}")
        resp.raise_for_status()
        return resp.json()

    def register(self, name: str, pl: str, email: str) -> str:
        body = {"name": name, "pl": pl, "email": email}
        res = self._post("/register", body)
        return res["id"]

    def select(self, problem_name: str) -> Dict[str, Any]:
        body = {"id": self.team_id, "problemName": problem_name}
        print(f"{body}")
        return self._post("/select", body)

    def explore(self, plans: List[str]) -> Dict[str, Any]:
        # Each plan is a string of digits '0'–'5'.
        # Returns dict with keys: 'results' and 'queryCount'
        body = {"id": self.team_id, "plans": plans}
        return self._post("/explore", body)

    def guess(self, map_desc: Dict[str, Any]) -> Dict[str, Any]:
        """
        {
            "rooms": [int],
            "startingRoom": int,
            "connections": [
                { "from": {"room": int, "door": int},
                  "to": {"room": int, "door": int} }
            ]
        }
        Returns dict with key 'correct': bool
        """
        body = {"id": self.team_id, "map": map_desc}
        return self._post("/guess", body)
