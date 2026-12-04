"""共享 pytest 配置。

LangGraph 1.1.x 会在导入阶段从 ``langgraph.checkpoint.base`` 发出
PendingDeprecationWarning。该警告早于 pytest 配置中的 filterwarnings，
因此在这里显式屏蔽；上游默认值稳定后可以删除这段处理。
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
