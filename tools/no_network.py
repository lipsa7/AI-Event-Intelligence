"""pytest plugin used by tools/requirements_check.py: any network connection fails the test (no paid calls)."""
import socket

_real = socket.socket.connect


def _blocked(self, address):
    host = address[0] if isinstance(address, tuple) else address
    if host in ("127.0.0.1", "localhost", "::1"):
        return _real(self, address)
    raise RuntimeError(f"network blocked during acceptance tests (tried {address})")


def pytest_configure(config):
    socket.socket.connect = _blocked
