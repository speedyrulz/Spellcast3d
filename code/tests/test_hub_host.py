"""--host: the hub for this computer alone says nothing; listening beyond it, the console says that anyone on the
network can use Spellcast3D, with no password (its checks against other websites are off then: server.local_only)."""

from __future__ import annotations

import pytest

from spellcast.__main__ import remote_warning


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "[::1]", "LOCALHOST"])
def test_this_computer_alone_says_nothing(host: str) -> None:
    assert remote_warning(host, 7770) is None


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.20", "my-pc"])
def test_listening_beyond_this_computer_is_said_plainly(host: str) -> None:
    said = remote_warning(host, 7771)
    assert said is not None and host in said and "7771" in said
    assert "no password" in said and "network you trust" in said
