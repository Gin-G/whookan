"""Admins, notifications, endorsements, edits, and one row per skill

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-29 01:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def skill_key(name: str) -> str:
    # A copy of app.db.session.skill_key as it was for this migration.
    return "".join(c for c in name.lower() if c.isalnum() or c in "+#") or name.lower()


def merge_duplicate_skills(db) -> None:
    """Keep the most used spelling of each skill and move everything to it."""
    used = "(SELECT count(*) FROM user_skills u WHERE u.skill_id = s.id)"
    keep = {}
    for skill_id, name in db.execute(sa.text(
            f"SELECT s.id, s.name FROM skills s ORDER BY {used} DESC, s.created_at, s.name")).all():
        key = skill_key(name)
        ids = {"old": skill_id, "new": keep.setdefault(key, skill_id)}
        if ids["old"] == ids["new"]:
            db.execute(sa.text("UPDATE skills SET key = :key WHERE id = :new"), {"key": key, **ids})
            continue
        db.execute(sa.text(
            "INSERT INTO user_skills (user_id, skill_id) SELECT user_id, :new FROM user_skills "
            "WHERE skill_id = :old ON CONFLICT DO NOTHING"), ids)
        db.execute(sa.text("DELETE FROM user_skills WHERE skill_id = :old"), ids)
        for table in ("help_requests", "forum_posts", "chat_messages"):
            db.execute(sa.text(f"UPDATE {table} SET skill_id = :new WHERE skill_id = :old"), ids)
        db.execute(sa.text("DELETE FROM skills WHERE id = :old"), ids)


def upgrade() -> None:
    op.add_column('app_users', sa.Column('is_admin', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('app_users', sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('forum_posts', sa.Column('edited_at', sa.DateTime(timezone=True)))
    op.add_column('post_comments', sa.Column('edited_at', sa.DateTime(timezone=True)))
    op.add_column('chat_messages', sa.Column('edited_at', sa.DateTime(timezone=True)))

    op.add_column('skills', sa.Column('key', sa.String()))
    merge_duplicate_skills(op.get_bind())
    op.alter_column('skills', 'key', nullable=False)
    op.create_index('ix_skills_key', 'skills', ['key'], unique=True)

    op.create_table(
        'endorsements',
        sa.Column('user_id', UUID, primary_key=True),
        sa.Column('skill_id', UUID, primary_key=True),
        sa.Column('endorser_id', UUID, sa.ForeignKey('app_users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        # Removing the skill from the profile removes its endorsements.
        sa.ForeignKeyConstraint(['user_id', 'skill_id'], ['user_skills.user_id', 'user_skills.skill_id'],
                                ondelete='CASCADE'),
    )
    op.create_table(
        'notifications',
        sa.Column('id', UUID, primary_key=True),
        sa.Column('user_id', UUID, sa.ForeignKey('app_users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('text', sa.String(), nullable=False),
        sa.Column('link', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('read_at', sa.DateTime(timezone=True)),
    )
    op.create_index('ix_notifications_user_id_created_at', 'notifications', ['user_id', 'created_at'])


def downgrade() -> None:
    op.drop_table('notifications')
    op.drop_table('endorsements')
    op.drop_index('ix_skills_key', table_name='skills')
    op.drop_column('skills', 'key')
    for table in ('chat_messages', 'post_comments', 'forum_posts'):
        op.drop_column(table, 'edited_at')
    op.drop_column('app_users', 'is_active')
    op.drop_column('app_users', 'is_admin')
