"""create pedigrees table

Revision ID: c4a8f1d6b2e9
Revises: b3f1c9d2e4a7
Create Date: 2027-01-01 00:01:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4a8f1d6b2e9'
down_revision: Union[str, Sequence[str], None] = 'b3f1c9d2e4a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'pedigrees',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('patient_id', sa.Integer(), nullable=False),
        sa.Column('condition_name', sa.String(length=200), nullable=False),
        sa.CheckConstraint(
            'length(trim(condition_name)) > 0',
            name='ck_pedigrees_condition_name_non_blank',
        ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('patient_id', name='uq_pedigrees_patient_id'),
    )
    op.create_index(
        op.f('ix_pedigrees_id'),
        'pedigrees',
        ['id'],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_pedigrees_id'), table_name='pedigrees')
    op.drop_table('pedigrees')
