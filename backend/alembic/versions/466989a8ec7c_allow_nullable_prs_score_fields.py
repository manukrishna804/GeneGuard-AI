"""allow nullable prs score fields

Revision ID: 466989a8ec7c
Revises: 7b66845e203f
Create Date: 2026-12-24 13:58:45.085733

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '466989a8ec7c'
down_revision: Union[str, Sequence[str], None] = '7b66845e203f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column(
        "prs_scores",
        "score_100",
        existing_type=sa.Float(),
        nullable=True,
    )
    op.alter_column(
        "prs_scores",
        "score_100_reference",
        existing_type=sa.String(length=50),
        nullable=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column(
        "prs_scores",
        "score_100_reference",
        existing_type=sa.String(length=50),
        nullable=False,
    )
    op.alter_column(
        "prs_scores",
        "score_100",
        existing_type=sa.Float(),
        nullable=False,
    )
