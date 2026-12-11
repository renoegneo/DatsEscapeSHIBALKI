"""Небольшой HTTP-клиент: только GET можно безопасно повторить."""
import os
import time
import requests

from . import config


class GameAPI:
    def __init__(self, logger=None):
        token = os.getenv("TOKEN")
        if not token:
            raise RuntimeError("Задайте TOKEN в переменных окружения")
        self._token = token
        self.session = requests.Session()
        self.session.headers.update({"X-Auth-Token": token, "Content-Type": "application/json"})
        self.logger = logger
        self._last_request = 0.0
        self.requests_this_turn = 0

    def reset_turn_count(self):
        count, self.requests_this_turn = self.requests_this_turn, 0
        return count

    def _request(self, method, path, **kwargs):
        url = config.BASE_URL + path
        attempts = 2 if method == "GET" else 1
        for attempt in range(attempts):
            delay = config.MIN_REQUEST_INTERVAL - (time.monotonic() - self._last_request)
            if delay > 0:
                time.sleep(delay)
            self._last_request = time.monotonic()
            self.requests_this_turn += 1
            try:
                response = self.session.request(method, url, timeout=config.REQUEST_TIMEOUT, **kwargs)
                response.raise_for_status()
                return response
            except requests.RequestException:
                if method != "GET" or attempt + 1 >= attempts:
                    raise

    def get_arena(self):
        return self._request("GET", "/api/arena").json()

    def post_move(self, round_id, turn_no, mice_orders):
        # Схема API называет список команд mice. POST никогда не повторяем:
        # после таймаута нельзя знать, успел ли сервер принять ход.
        return self._request("POST", "/api/move", json={"roundId": round_id, "turnNo": turn_no, "mice": mice_orders})

    def get_logs(self):
        return self._request("GET", "/api/logs").json()

    def get_rounds(self):
        return self._request("GET", "/api/rounds").json()
