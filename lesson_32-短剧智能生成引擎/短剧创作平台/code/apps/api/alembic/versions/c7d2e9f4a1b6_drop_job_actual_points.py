"""移除任务表上越界的实际点数字段

Revision ID: c7d2e9f4a1b6
Revises: 3b0f8e7a0ba8
Create Date: 2026-12-21 17:10:00

实际成本归属生成记录；执行器返回的实际点数仍可保存在任务 result 快照中。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c7d2e9f4a1b6"
down_revision: Union[str, None] = "3b0f8e7a0ba8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 使用 batch 模式兼容 SQLite；任务表不承担成本汇总职责。
    with op.batch_alter_table("job") as batch_op:
        batch_op.drop_column("actual_points")


def downgrade() -> None:
    # 回滚仅恢复技术列；历史任务的实际点数无法从该列反向补齐。
    with op.batch_alter_table("job") as batch_op:
        batch_op.add_column(sa.Column("actual_points", sa.Integer(), nullable=True))
