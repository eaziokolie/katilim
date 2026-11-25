from flask import request
from flask_login import current_user
from app.ext import db
from app.models.audit import AuditLog


def log_action(action: str, target_type: str = None, target_id: str = None, details: str = None, user_id: int = None):
    """Record an audit trail entry for accountability and thesis security verification."""
    try:
        actor_id = user_id or (current_user.id if current_user and current_user.is_authenticated else None)
        ip = None
        if request:
            ip = request.headers.get('X-Forwarded-For', request.remote_addr)
            if ip and ',' in ip:
                ip = ip.split(',')[0].strip()

        log_entry = AuditLog(
            user_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            details=details,
            ip_address=ip
        )
        db.session.add(log_entry)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        # In audit logging, failure to log should not crash main operation, but warning printed
        print(f"[AuditLog Error] Could not write audit log: {e}")
