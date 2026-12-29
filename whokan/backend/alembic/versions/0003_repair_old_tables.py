"""Bring tables made before Alembic up to what 0001 describes

The live database was created by an early version of the app and marked as 0001
without having its structure. Its user_skills and help_requests still pointed at
the old "users" table, so nobody could add a skill or ask for help. Does nothing
to a database that 0001 created.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-29 02:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0003'
down_revision: Union[str, None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())

    for table, column in (('user_skills', 'user_id'), ('help_requests', 'requester_id'), ('help_requests', 'helper_id')):
        for key in inspector.get_foreign_keys(table):
            if key['constrained_columns'] == [column] and key['referred_table'] == 'users':
                op.drop_constraint(key['name'], table, type_='foreignkey')
                if table == 'user_skills':
                    # Links of the old example people, who have no account now.
                    op.execute("DELETE FROM user_skills WHERE user_id NOT IN (SELECT id FROM app_users)")
                op.create_foreign_key(key['name'], table, 'app_users', [column], ['id'])

    if 'skill_id' not in {c['name'] for c in inspector.get_columns('help_requests')}:
        # Fails, changing nothing, if there are requests: they'd need a skill.
        op.add_column('help_requests', sa.Column('skill_id', postgresql.UUID(as_uuid=True), nullable=False))
        op.create_foreign_key('help_requests_skill_id_fkey', 'help_requests', 'skills', ['skill_id'], ['id'])
        op.drop_column('help_requests', 'skill_needed')
        op.drop_column('help_requests', 'title')


def downgrade() -> None:
    pass
