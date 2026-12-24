"""merge prs and doctors heads

Revision ID: 7b66845e203f
Revises: d5fb26d0cde1, 7f48ebdf51ce
Create Date: 2026-12-24 13:39:16.763695

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7b66845e203f'
down_revision: Union[str, Sequence[str], None] = ('d5fb26d0cde1', '7f48ebdf51ce')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
