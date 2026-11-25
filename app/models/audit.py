from datetime import datetime, timezone
from app.ext import db


class AuditLog(db.Model):
    __tablename__ = 'audit_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    action = db.Column(db.String(100), nullable=False, index=True)  # e.g. "CREATE_SESSION", "UPDATE_ATTENDANCE"
    target_type = db.Column(db.String(50), nullable=True)  # e.g. "AttendanceRecord", "User"
    target_id = db.Column(db.String(50), nullable=True)
    details = db.Column(db.Text, nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    def __repr__(self) -> str:
        return f"<AuditLog {self.action} by User:{self.user_id} at {self.created_at}>"


class SystemSetting(db.Model):
    __tablename__ = 'system_settings'

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(64), unique=True, nullable=False)
    value = db.Column(db.String(255), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    @classmethod
    def get_value(cls, key: str, default=None):
        setting = cls.query.filter_by(key=key).first()
        return setting.value if setting else default

    def __repr__(self) -> str:
        return f"<SystemSetting {self.key}={self.value}>"
