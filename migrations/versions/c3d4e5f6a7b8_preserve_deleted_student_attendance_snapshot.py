"""Preserve deleted student attendance records with archived student snapshot columns

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-11-28 18:12:00

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c3d4e5f6a7b8'
down_revision = 'b2c3d4e5f6a7'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('attendance_records', schema=None) as batch_op:
        batch_op.alter_column('student_id', existing_type=sa.Integer(), nullable=True)
        batch_op.add_column(sa.Column('archived_student_name', sa.String(length=150), nullable=True))
        batch_op.add_column(sa.Column('archived_index_number', sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column('archived_group_name', sa.String(length=50), nullable=True))


def downgrade():
    with op.batch_alter_table('attendance_records', schema=None) as batch_op:
        batch_op.drop_column('archived_group_name')
        batch_op.drop_column('archived_index_number')
        batch_op.drop_column('archived_student_name')
        batch_op.alter_column('student_id', existing_type=sa.Integer(), nullable=False)
