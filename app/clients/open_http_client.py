import time

import httpx

# httpx closes an idle connection after 5s, sooner than a player types the next search.
_KEEP_IDLE_SECONDS = 120.0
# The two caps are httpx's defaults, which it drops once any limit is given.
_LIMITS = httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=_KEEP_IDLE_SECONDS)

# How a call fails when the other side closes a connection just as it is reused. httpx notices one
# closed earlier by itself. Timeouts are left out: trying those again would double the wait.
_DROPPED = (httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError)


class OpenHttpClient:
    """One hosted service's HTTP connections, kept open between calls (#185).

    They open on the first call, so the owner needs no running event loop, and stay open until
    `aclose`. A call after that opens new ones.
    """

    def __init__(self, *, timeout_seconds: float) -> None:
        self._timeout_seconds = timeout_seconds
        self._client: httpx.AsyncClient | None = None

    async def post(self, url: str, *, headers: dict[str, str], json: dict) -> httpx.Response:
        """The service's answer; raises on an error status. A dropped connection is tried
        once more, in what is left of the timeout."""
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self._timeout_seconds, limits=_LIMITS)
        client = self._client
        started = time.monotonic()
        try:
            response = await client.post(url, headers=headers, json=json)
        except _DROPPED:
            seconds_left = self._timeout_seconds - (time.monotonic() - started)
            if seconds_left <= 0:
                raise
            response = await client.post(url, headers=headers, json=json, timeout=seconds_left)
        response.raise_for_status()
        return response

    async def aclose(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.aclose()
