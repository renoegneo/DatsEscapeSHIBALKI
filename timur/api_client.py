import requests
from requests.adapters import HTTPAdapter


class GameClient:
    """HTTP-клиент с постоянным соединением (Keep-Alive) для минимального отклика."""

    def __init__(self, base_url: str, token: str, timeout: float = 2.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        adapter = HTTPAdapter(pool_connections=4, pool_maxsize=4)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        self.session.headers.update({
            "X-Auth-Token": token,
            "Content-Type": "application/json",
            "Connection": "keep-alive",
        })

    def get_rounds(self) -> dict:
        resp = self.session.get(f"{self.base_url}/api/rounds", timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def get_arena(self) -> dict:
        resp = self.session.get(f"{self.base_url}/api/arena", timeout=self.timeout)
        if resp.status_code == 400:
            return {"_error": resp.json(), "_status": 400}
        resp.raise_for_status()
        return resp.json()

    def post_move(self, payload: dict) -> dict:
        resp = self.session.post(
            f"{self.base_url}/api/move",
            json=payload,
            timeout=self.timeout,
        )
        if resp.status_code == 400:
            return {"_error": resp.json(), "_status": 400}
        resp.raise_for_status()
        return resp.json()

    def get_logs(self) -> list[dict]:
        resp = self.session.get(f"{self.base_url}/api/logs", timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()
