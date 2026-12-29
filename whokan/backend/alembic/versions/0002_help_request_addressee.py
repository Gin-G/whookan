"""Remember who a help request was addressed to

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-29 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0002'
down_revision: Union[str, None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('help_requests', sa.Column('addressed_to_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        'help_requests_addressed_to_id_fkey', 'help_requests', 'app_users', ['addressed_to_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint('help_requests_addressed_to_id_fkey', 'help_requests', type_='foreignkey')
    op.drop_column('help_requests', 'addressed_to_id')
