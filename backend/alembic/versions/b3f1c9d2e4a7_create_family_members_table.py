"""create family members table

Revision ID: b3f1c9d2e4a7
Revises: 466989a8ec7c
Create Date: 2027-01-01 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b3f1c9d2e4a7'
down_revision: Union[str, Sequence[str], None] = '466989a8ec7c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'family_members',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('patient_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('sex', sa.String(length=10), nullable=False),
        sa.Column(
            'affected_status',
            sa.String(length=10),
            server_default=sa.text("'unknown'"),
            nullable=False,
        ),
        sa.Column(
            'is_proband',
            sa.Boolean(),
            server_default=sa.text('false'),
            nullable=False,
        ),
        sa.Column('mother_id', sa.Integer(), nullable=True),
        sa.Column('father_id', sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "sex IN ('male', 'female', 'unknown')",
            name='ck_family_members_sex',
        ),
        sa.CheckConstraint(
            "affected_status IN ('affected', 'unaffected', 'unknown')",
            name='ck_family_members_affected_status',
        ),
        sa.CheckConstraint(
            'mother_id IS NULL OR mother_id <> id',
            name='ck_family_members_not_own_mother',
        ),
        sa.CheckConstraint(
            'father_id IS NULL OR father_id <> id',
            name='ck_family_members_not_own_father',
        ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.ForeignKeyConstraint(
            ['mother_id'],
            ['family_members.id'],
            ondelete='SET NULL',
        ),
        sa.ForeignKeyConstraint(
            ['father_id'],
            ['family_members.id'],
            ondelete='SET NULL',
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_family_members_id'),
        'family_members',
        ['id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_family_members_patient_id'),
        'family_members',
        ['patient_id'],
        unique=False,
    )
    op.create_index(
        'uq_family_members_one_proband_per_patient',
        'family_members',
        ['patient_id'],
        unique=True,
        sqlite_where=sa.text('is_proband = 1'),
        postgresql_where=sa.text('is_proband = true'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        'uq_family_members_one_proband_per_patient',
        table_name='family_members',
    )
    op.drop_index(
        op.f('ix_family_members_patient_id'),
        table_name='family_members',
    )
    op.drop_index(
        op.f('ix_family_members_id'),
        table_name='family_members',
    )
    op.drop_table('family_members')
