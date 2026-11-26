from datetime import datetime, timezone
from app.ext import db


class AcademicTerm(db.Model):
    __tablename__ = 'academic_terms'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)  # e.g. "Winter 2026/2027"
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    is_current = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    courses = db.relationship('Course', backref='term', lazy='dynamic', cascade='all, delete-orphan')

    def __repr__(self) -> str:
        return f"<AcademicTerm {self.name}>"


class StudentProfile(db.Model):
    __tablename__ = 'student_profiles'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    student_index_number = db.Column(db.String(32), unique=True, nullable=False, index=True)
    course = db.Column(db.String(64), nullable=True, default='Information Technology')
    academic_year = db.Column(db.Integer, nullable=True, default=1)
    group_name = db.Column(db.String(50), nullable=True, default='Group 1')
    year_of_study = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    enrollments = db.relationship('Enrollment', backref='student_profile', lazy='dynamic', cascade='all, delete-orphan')
    attendance_records = db.relationship('AttendanceRecord', backref='student_profile', lazy='dynamic', cascade='all, delete-orphan')
    correction_requests = db.relationship('CorrectionRequest', backref='student_profile', lazy='dynamic', cascade='all, delete-orphan')

    def __repr__(self) -> str:
        return f"<StudentProfile {self.student_index_number} ({self.user.username})>"


class Course(db.Model):
    __tablename__ = 'courses'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False, index=True)  # e.g. "INF301"
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    term_id = db.Column(db.Integer, db.ForeignKey('academic_terms.id'), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    enrollments = db.relationship('Enrollment', backref='course', lazy='dynamic', cascade='all, delete-orphan')
    sessions = db.relationship('AttendanceSession', backref='course', lazy='dynamic', cascade='all, delete-orphan')

    def __repr__(self) -> str:
        return f"<Course {self.code} - {self.name}>"


class TeacherGroupAssignment(db.Model):
    __tablename__ = 'teacher_group_assignments'

    id = db.Column(db.Integer, primary_key=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    course = db.Column(db.String(64), nullable=False)
    academic_year = db.Column(db.Integer, nullable=False)
    group_name = db.Column(db.String(50), nullable=False)
    subject = db.Column(db.String(150), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationship
    teacher = db.relationship('User', backref=db.backref('group_assignments', lazy='dynamic', cascade='all, delete-orphan'))

    __table_args__ = (
        db.UniqueConstraint('teacher_id', 'course', 'academic_year', 'group_name', 'subject', name='uq_teacher_group_assignment'),
    )

    def __repr__(self):
        return f"<TeacherGroupAssignment Teacher:{self.teacher_id} {self.course} Year {self.academic_year} {self.group_name}>"


class Enrollment(db.Model):
    __tablename__ = 'enrollments'
    __table_args__ = (
        db.UniqueConstraint('student_id', 'course_id', name='uq_student_course_enrollment'),
    )

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('student_profiles.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('courses.id'), nullable=False)
    enrolled_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)

    def __repr__(self):
        return f"<Enrollment Student:{self.student_id} Course:{self.course_id}>"
