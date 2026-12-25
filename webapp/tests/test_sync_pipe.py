"""The Curodav pipe (src/routers/sync_pipe.py, canon 5.1, FS-9): a paired computer's signed WebSocket goes on to the server's
Syncthing on 127.0.0.1; everyone else gets the plain 404 before anything opens."""

from __future__ import annotations

import base64
import socket
import threading

import pytest
from starlette.testclient import WebSocketDenialResponse

from src import sync_computers, syncthing_service as st
from tests.test_api_access import _conn, app_client  # noqa: F401
from tests.test_sync_pairing import _key, _pair, fake, home  # noqa: F401


@pytest.fixture
def echo(monkeypatch):
    """Stands in for the server's Syncthing: answers every byte back, upper-cased."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    port = srv.getsockname()[1]

    def serve():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            def one(c=c):
                while data := c.recv(65536):
                    c.sendall(data.upper())
                c.close()
            threading.Thread(target=one, daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setattr(st, "sync_port", lambda: port)
    yield port
    srv.close()


def _headers(client, private, computer):
    nonce = client.get("/api/v1/sync/challenge", headers={"X-Curodav-Computer": computer}).json()["challenge"]
    sig = base64.b64encode(private.sign(sync_computers.signed_message(nonce, "GET", "/sync/pipe", b""))).decode()
    return {"X-Curodav-Computer": computer, "X-Curodav-Challenge": nonce, "X-Curodav-Signature": sig}


def test_a_paired_computer_reaches_syncthing_and_nobody_else_does(app_client, fake, home, echo):
    private, public = _key()
    computer = _pair(app_client, public).json()["computer_id"]
    with app_client.websocket_connect("/sync/pipe", headers=_headers(app_client, private, computer)) as ws:
        ws.send_bytes(b"syncthing tls bytes")
        assert ws.receive_bytes() == b"SYNCTHING TLS BYTES"
    # through the tunnel, as away from home: still fine, the signature is what counts
    away = {**_headers(app_client, private, computer), "Cf-Connecting-Ip": "203.0.113.7"}
    with app_client.websocket_connect("/sync/pipe", headers=away) as ws:
        ws.send_bytes(b"x")
        assert ws.receive_bytes() == b"X"
    thief, _ = _key()
    for headers in ({}, {"X-Curodav-Computer": computer}, _headers(app_client, thief, computer)):
        with pytest.raises(WebSocketDenialResponse) as refused:
            with app_client.websocket_connect("/sync/pipe", headers=headers):
                pass
        assert refused.value.status_code == 404
    # a used challenge can't open a second pipe
    used = _headers(app_client, private, computer)
    with app_client.websocket_connect("/sync/pipe", headers=used):
        pass
    with pytest.raises(WebSocketDenialResponse):
        with app_client.websocket_connect("/sync/pipe", headers=used):
            pass
