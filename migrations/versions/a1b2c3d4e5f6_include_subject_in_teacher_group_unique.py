"""Include subject in teacher_group_assignments unique constraint

Revision ID: a1b2c3d4e5f6
Revises: ff4d150bd91c
Create Date: 2026-11-26 18:36:00

"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'a1b2c3d4e5f6'
down_revision = 'ff4d150bd91c'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('teacher_group_assignments', schema=None) as batch_op:
        batch_op.drop_constraint('uq_teacher_group_assignment', type_='unique')
        batch_op.create_unique_constraint(
            'uq_teacher_group_assignment',
            ['teacher_id', 'course', 'academic_year', 'group_name', 'subject'],
        )


def downgrade():
    with op.batch_alter_table('teacher_group_assignments', schema=None) as batch_op:
        batch_op.drop_constraint('uq_teacher_group_assignment', type_='unique')
        batch_op.create_unique_constraint(
            'uq_teacher_group_assignment',
            ['teacher_id', 'course', 'academic_year', 'group_name'],
        )
