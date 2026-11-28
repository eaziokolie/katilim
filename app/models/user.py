from datetime import datetime, timezone, timedelta
from enum import Enum
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from itsdangerous import URLSafeTimedSerializer
from app.ext import db, login_manager


class UserRole(str, Enum):
    ADMIN = 'admin'
    TEACHER = 'teacher'
    STUDENT = 'student'


class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    first_name = db.Column(db.String(64), nullable=False)
    last_name = db.Column(db.String(64), nullable=False)
    role = db.Column(db.String(20), nullable=False, default=UserRole.STUDENT.value, index=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False
    )
    password_reset_token = db.Column(db.String(256), nullable=True, unique=True)
    password_reset_expires = db.Column(db.DateTime, nullable=True)
    legal_acknowledged_version = db.Column(db.String(32), nullable=True)
    legal_acknowledged_at = db.Column(db.DateTime, nullable=True)

    # Relationships
    student_profile = db.relationship('StudentProfile', backref='user', uselist=False, cascade='all, delete-orphan')
    taught_courses = db.relationship('Course', backref='teacher', foreign_keys='Course.teacher_id', lazy='dynamic')
    conducted_sessions = db.relationship('AttendanceSession', backref='teacher', foreign_keys='AttendanceSession.teacher_id', lazy='dynamic')
    marked_records = db.relationship('AttendanceRecord', backref='marked_by', foreign_keys='AttendanceRecord.marked_by_user_id', lazy='dynamic')
    audit_logs = db.relationship('AuditLog', backref='user', lazy='dynamic')

    def set_password(self, password: str) -> None:
        """Hash and store password using Werkzeug."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verify candidate password against stored hash."""
        return check_password_hash(self.password_hash, password)

    def generate_password_reset_token(self, expires_in_minutes: int = 30) -> str:
        """Generate a time-limited, single-use password reset token."""
        from flask import current_app
        serializer = URLSafeTimedSerializer(self._secret())
        salt = current_app.config.get('PASSWORD_RESET_TOKEN_SALT', 'password-reset-salt')
        token = serializer.dumps(self.username, salt=salt)
        self.password_reset_token = token
        self.password_reset_expires = datetime.now(timezone.utc) + timedelta(minutes=expires_in_minutes)
        db.session.add(self)
        db.session.commit()
        return token

    @staticmethod
    def _secret() -> str:
        from flask import current_app
        return current_app.config['SECRET_KEY']

    @staticmethod
    def verify_password_reset_token(token: str):
        """Verify a password reset token and return the User if valid, else None."""
        from flask import current_app
        serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        salt = current_app.config.get('PASSWORD_RESET_TOKEN_SALT', 'password-reset-salt')
        try:
            username = serializer.loads(token, salt=salt, max_age=current_app.config.get('PASSWORD_RESET_EXPIRY_MINUTES', 30) * 60)
        except Exception:
            return None
        user = User.query.filter_by(username=username).first()
        if not user or user.password_reset_token != token:
            return None
        if user.password_reset_expires:
            expires = user.password_reset_expires
            if expires.tzinfo is None:
                from datetime import timezone as _tz
                expires = expires.replace(tzinfo=_tz.utc)
            if expires < datetime.now(timezone.utc):
                return None
        return user

    def clear_password_reset_token(self):
        """Clear the password reset token fields after successful use."""
        self.password_reset_token = None
        self.password_reset_expires = None
        db.session.add(self)
        db.session.commit()

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    @property
    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN.value

    @property
    def is_teacher(self) -> bool:
        return self.role == UserRole.TEACHER.value

    @property
    def is_student(self) -> bool:
        return self.role == UserRole.STUDENT.value

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role})>"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))
