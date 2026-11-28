"""Allow nullable teacher_id on attendance_sessions and marked_by_user_id on attendance_records

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-11-28 18:00:00

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b2c3d4e5f6a7'
down_revision = 'a1b2c3d4e5f6'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('attendance_sessions', schema=None) as batch_op:
        batch_op.alter_column('teacher_id', existing_type=sa.Integer(), nullable=True)

    with op.batch_alter_table('attendance_records', schema=None) as batch_op:
        batch_op.alter_column('marked_by_user_id', existing_type=sa.Integer(), nullable=True)


def downgrade():
    with op.batch_alter_table('attendance_records', schema=None) as batch_op:
        batch_op.alter_column('marked_by_user_id', existing_type=sa.Integer(), nullable=False)

    with op.batch_alter_table('attendance_sessions', schema=None) as batch_op:
        batch_op.alter_column('teacher_id', existing_type=sa.Integer(), nullable=False)
