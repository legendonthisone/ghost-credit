"""Shared test setup: no test may reach the network."""

from __future__ import annotations

import socket
from typing import Any

import pytest


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make creating a socket fail, so a test can never make a network call."""

    def _refuse(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("network access is blocked in tests")

    monkeypatch.setattr(socket, "socket", _refuse)


# Older pipeline tests were written when every check asked Paystack. They run
# with routing switched to "always ask Paystack" so they keep testing what they
# were written for. A test module that sets ROUTING_REAL = True uses the real
# routing rules instead.
def _always_ask_paystack(parsed: Any, hints: Any, prefixes: Any = None, pattern: Any = None) -> Any:
    """Stand-in route: always ask Paystack, add no flags."""
    from ghost_credit.routing import Route

    return Route(True)


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Switch old pipeline tests to the always-ask route, unless the module opts out."""
    import ghost_credit.pipeline as pipeline

    item._real_route = pipeline.decide_route  # type: ignore[attr-defined]
    if not getattr(item.module, "ROUTING_REAL", False):
        pipeline.decide_route = _always_ask_paystack


def pytest_runtest_teardown(item: pytest.Item) -> None:
    """Put the real routing function back after each test."""
    import ghost_credit.pipeline as pipeline

    pipeline.decide_route = item._real_route  # type: ignore[attr-defined]