"""Add subject to attendance_sessions and teacher_group_assignments

Revision ID: ff4d150bd91c
Revises: 
Create Date: 2026-11-26 16:55:52.009541

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'ff4d150bd91c'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('attendance_sessions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('subject', sa.String(length=150), nullable=True))

    with op.batch_alter_table('teacher_group_assignments', schema=None) as batch_op:
        batch_op.add_column(sa.Column('subject', sa.String(length=150), nullable=True))


def downgrade():
    with op.batch_alter_table('teacher_group_assignments', schema=None) as batch_op:
        batch_op.drop_column('subject')

    with op.batch_alter_table('attendance_sessions', schema=None) as batch_op:
        batch_op.drop_column('subject')
