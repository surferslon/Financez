import json
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


class ClientApi:
    TIMEOUT = 3

    def __init__(self, url, token):
        self.url = url.rstrip("/")
        self.token = token

    def is_secure(self):
        """Password hashes must not travel unencrypted over the network."""
        parts = urlsplit(self.url)
        return parts.scheme == "https" or parts.hostname in ("localhost", "127.0.0.1")

    def put_user(self, username, data):
        self._call("PUT", self._user_path(username), data)

    def get_entries(self, username):
        return self._call("GET", f"{self._user_path(username)}/entries")

    def delete_entries(self, username, ids):
        self._call("POST", f"{self._user_path(username)}/entries/delete", {"ids": ids})

    def _user_path(self, username):
        return f"/api/users/{quote(username, safe='')}"

    def _call(self, method, path, payload=None):
        request = Request(
            self.url + path,
            data=None if payload is None else json.dumps(payload).encode(),
            method=method,
            headers={"Content-Type": "application/json"},
        )
        request.add_unredirected_header("Authorization", f"Bearer {self.token}")
        with urlopen(request, timeout=self.TIMEOUT) as response:
            body = response.read()
        return json.loads(body) if body else None
