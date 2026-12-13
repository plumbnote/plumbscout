"""Shared test setup: unit tests must never depend on real DNS."""

import ipaddress
import socket

import pytest

_real_getaddrinfo = socket.getaddrinfo


@pytest.fixture(autouse=True)
def _offline_dns(monkeypatch):
    """Resolve made-up hostnames (a.com, supplier.example) to a public address without the network.

    IP literals and localhost still resolve for real, so the private-address guard is tested honestly.
    """

    def fake(host, port, *args, **kwargs):
        try:
            ipaddress.ip_address(str(host).strip("[]"))
        except ValueError:
            if host not in ("localhost", None):
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port or 0))]
        return _real_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr("plumbscout.retrieval.socket.getaddrinfo", fake)


@pytest.fixture(autouse=True)
def _close_leaked_windows():
    """Close and delete any top-level Qt widgets a test leaves behind, so timers and watchers stop."""
    yield
    import sys

    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
