"""add generated_by column to ai_messages

Revision ID: 8f3a9c2d7b10
Revises: 4c708f704360
Create Date: 2026-12-23
"""
from alembic import op
import sqlalchemy as sa

revision = "8f3a9c2d7b10"
down_revision = "4c708f704360"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_messages", sa.Column("generated_by", sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column("ai_messages", "generated_by")
