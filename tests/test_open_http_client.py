import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpx
import pytest

from app.clients.open_http_client import OpenHttpClient
from tests.mock_http import answer_http_with

_OK = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}"


class _Server:
    """A local HTTP server that can hang up on a connection. `answers` decides, from a request's
    place on its connection (1 is the first), whether it is answered or the connection dropped."""

    def __init__(self, answers: Callable[[int], bool], *, closes_when_idle: bool = False, delay: float = 0) -> None:
        self._answers = answers
        self._closes_when_idle = closes_when_idle
        self._delay = delay
        self.connections = 0
        self.requests = 0
        self.url = ""

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.connections += 1
        on_this_connection = 0
        try:
            while head := await reader.readuntil(b"\r\n\r\n"):
                length = next(int(h.split(b":")[1]) for h in head.split(b"\r\n") if h.lower().startswith(b"content-length"))
                await reader.readexactly(length)
                self.requests += 1
                on_this_connection += 1
                await asyncio.sleep(self._delay)
                if not self._answers(on_this_connection):
                    break
                writer.write(_OK)
                await writer.drain()
                if self._closes_when_idle:
                    break
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        writer.close()

    @asynccontextmanager
    async def running(self) -> AsyncIterator["_Server"]:
        server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
        try:
            yield self
        finally:
            server.close()


@pytest.fixture
async def client() -> AsyncIterator[OpenHttpClient]:
    client = OpenHttpClient(timeout_seconds=2.0)
    yield client
    await client.aclose()


async def _post(client: OpenHttpClient, server: _Server) -> int:
    return (await client.post(server.url, headers={}, json={})).status_code


async def test_calls_reuse_the_connection(client: OpenHttpClient) -> None:
    async with _Server(lambda n: True).running() as server:
        for _ in range(3):
            await _post(client, server)
        await client.aclose()

    assert (server.requests, server.connections) == (3, 1)


async def test_a_call_works_after_the_other_side_closed_the_idle_connection(client: OpenHttpClient) -> None:
    async with _Server(lambda n: True, closes_when_idle=True).running() as server:
        await _post(client, server)
        await asyncio.sleep(0.05)

        assert await _post(client, server) == 200


async def test_a_call_works_when_the_connection_closes_just_as_it_is_sent(client: OpenHttpClient) -> None:
    async with _Server(lambda n: n == 1).running() as server:
        await _post(client, server)

        assert await _post(client, server) == 200


async def test_a_service_that_keeps_hanging_up_fails_after_a_second_try(client: OpenHttpClient) -> None:
    async with _Server(lambda n: False).running() as server:
        with pytest.raises(httpx.TransportError):
            await _post(client, server)

    assert server.requests == 2


async def test_both_tries_together_stay_within_the_timeout() -> None:
    client = OpenHttpClient(timeout_seconds=1.0)
    async with _Server(lambda n: False, delay=0.7).running() as server:
        # The second try has 0.3s left, so it times out before the server hangs up again.
        with pytest.raises(httpx.ReadTimeout):
            await _post(client, server)
    await client.aclose()


async def test_a_slow_call_is_not_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    tries = 0

    def time_out(request: httpx.Request) -> httpx.Response:
        nonlocal tries
        tries += 1
        raise httpx.ReadTimeout("timed out")

    answer_http_with(monkeypatch, time_out)

    with pytest.raises(httpx.ReadTimeout):
        await OpenHttpClient(timeout_seconds=2.0).post("http://test/", headers={}, json={})

    assert tries == 1
