from datetime import datetime, timezone
from enum import Enum
from app.ext import db


class AttendanceStatus(str, Enum):
    PRESENT = 'present'
    ABSENT = 'absent'
    LATE = 'late'
    EXCUSED = 'excused'


class SessionStatus(str, Enum):
    SCHEDULED = 'scheduled'
    COMPLETED = 'completed'
    CANCELLED = 'cancelled'


class CorrectionStatus(str, Enum):
    PENDING = 'pending'
    APPROVED = 'approved'
    REJECTED = 'rejected'


class AttendanceSession(db.Model):
    __tablename__ = 'attendance_sessions'

    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey('courses.id'), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    academic_year = db.Column(db.Integer, nullable=True)
    group_name = db.Column(db.String(50), nullable=True)
    session_date = db.Column(db.Date, nullable=False, index=True)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    subject = db.Column(db.String(150), nullable=True)
    title = db.Column(db.String(150), nullable=False)  # e.g. "Lecture 04: Relational Databases"
    room = db.Column(db.String(50), nullable=True, default='Lab 204')
    status = db.Column(db.String(20), default=SessionStatus.COMPLETED.value, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    checkin_code = db.Column(db.String(10), nullable=True)  # e.g. "4821" or None
    late_threshold_minutes = db.Column(db.Integer, default=15, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    records = db.relationship('AttendanceRecord', backref='session', lazy='dynamic', cascade='all, delete-orphan')

    @property
    def total_students(self) -> int:
        return self.records.count()

    @property
    def present_count(self) -> int:
        return self.records.filter_by(status=AttendanceStatus.PRESENT.value).count()

    @property
    def absent_count(self) -> int:
        return self.records.filter_by(status=AttendanceStatus.ABSENT.value).count()

    @property
    def late_count(self) -> int:
        return self.records.filter_by(status=AttendanceStatus.LATE.value).count()

    @property
    def excused_count(self) -> int:
        return self.records.filter_by(status=AttendanceStatus.EXCUSED.value).count()

    def __repr__(self) -> str:
        return f"<AttendanceSession {self.id} - Course {self.course_id} on {self.session_date}>"


class AttendanceRecord(db.Model):
    __tablename__ = 'attendance_records'
    __table_args__ = (
        db.UniqueConstraint('session_id', 'student_id', name='uq_session_student_attendance'),
    )

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('attendance_sessions.id'), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey('student_profiles.id'), nullable=True)
    archived_student_name = db.Column(db.String(150), nullable=True)
    archived_index_number = db.Column(db.String(32), nullable=True)
    archived_group_name = db.Column(db.String(50), nullable=True)
    status = db.Column(db.String(20), default=AttendanceStatus.ABSENT.value, nullable=False, index=True)
    check_type = db.Column(db.String(30), default='none', nullable=True)  # 'self_checked', 'teacher_checked', 'none'
    checkin_timestamp = db.Column(db.DateTime, nullable=True)
    arrival_time = db.Column(db.Time, nullable=True)
    remarks = db.Column(db.String(255), nullable=True)
    marked_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    marked_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    # Relationships
    corrections = db.relationship('CorrectionRequest', backref='record', lazy='dynamic', cascade='all, delete-orphan')

    @property
    def has_pending_dispute(self) -> bool:
        return self.corrections.filter_by(status=CorrectionStatus.PENDING.value).first() is not None

    @property
    def has_rejected_dispute(self) -> bool:
        return self.corrections.filter_by(status=CorrectionStatus.REJECTED.value).first() is not None

    @property
    def is_student_deleted(self) -> bool:
        return self.student_id is None

    @property
    def display_student_name(self) -> str:
        if self.student_profile and self.student_profile.user:
            return self.student_profile.user.full_name
        return self.archived_student_name or 'Deleted Student'

    @property
    def display_index_number(self) -> str:
        if self.student_profile:
            return self.student_profile.student_index_number
        return self.archived_index_number or '—'

    @property
    def check_label(self) -> str:
        if self.status == AttendanceStatus.PRESENT.value:
            if self.check_type == 'self_checked' or (self.student_profile and self.marked_by_user_id == self.student_profile.user_id):
                return 'Self-Checked'
            return 'Checked by Teacher'
        elif self.status == AttendanceStatus.LATE.value:
            return 'Late'
        elif self.status == AttendanceStatus.EXCUSED.value:
            return 'Excused'
        return 'Absent'

    def __repr__(self) -> str:
        return f"<AttendanceRecord Session:{self.session_id} Student:{self.student_id} Status:{self.status}>"


class CorrectionRequest(db.Model):
    __tablename__ = 'correction_requests'

    id = db.Column(db.Integer, primary_key=True)
    record_id = db.Column(db.Integer, db.ForeignKey('attendance_records.id'), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey('student_profiles.id'), nullable=False)
    requested_status = db.Column(db.String(20), nullable=False)
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default=CorrectionStatus.PENDING.value, nullable=False, index=True)
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    review_comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationship to reviewer
    reviewer = db.relationship('User', foreign_keys=[reviewed_by_id], backref='reviewed_corrections')

    def __repr__(self) -> str:
        return f"<CorrectionRequest Record:{self.record_id} Status:{self.status}>"
