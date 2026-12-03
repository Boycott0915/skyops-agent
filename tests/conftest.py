"""Shared pytest configuration.

LangGraph 1.1.x emits a pending-deprecation warning at *import time* from
``langgraph.checkpoint.base``. Import-time warnings fire before pytest's
``filterwarnings`` ini option is applied, so we silence it here. Remove this
once the upstream default is settled.
"""

import warnings

import pytest

from skyops.core.config import get_settings
from tests.auth_helpers import configure_oidc


@pytest.fixture
def oidc_enabled(monkeypatch):  # type: ignore[no-untyped-def]
    configure_oidc(monkeypatch)
    yield
    get_settings.cache_clear()


warnings.filterwarnings(
    "ignore",
    message="The default value of `allowed_objects` will change.*",
    category=PendingDeprecationWarning,
)
