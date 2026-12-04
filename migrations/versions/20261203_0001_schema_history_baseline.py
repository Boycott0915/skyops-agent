"""创建 schema 历史基线。

修订 ID：20261203_0001
上一版本：无
创建日期：2026-12-03
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261203_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 这里只建立迁移基线；业务表由后续版本逐步加入。
    op.execute("SELECT 1")


def downgrade() -> None:
    op.execute("SELECT 1")
