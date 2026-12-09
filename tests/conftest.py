"""Test defaults: the local Windows account is not in the site policy."""

import pytest

from pex88 import profile


@pytest.fixture(autouse=True)
def allow_all_technologies(monkeypatch, request):
    """Treat the test account as an admin unless the test checks the policy."""
    cls = getattr(getattr(request, "node", None), "cls", None)
    if cls is not None and cls.__name__ == "Access":
        return
    monkeypatch.setattr(
        profile, "allowed_technologies",
        lambda cfg, account=None, host=None: profile.technology_ids())
