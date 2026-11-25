from functools import wraps
from flask import abort, flash, redirect, url_for
from flask_login import current_user
from app.models.user import UserRole


def role_required(*roles):
    """Decorator to enforce specific user role(s)."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for('auth.login'))
            if not current_user.is_active:
                flash('Your account has been deactivated. Please contact the administrator.', 'danger')
                return redirect(url_for('auth.logout'))
            if current_user.role not in [r.value if isinstance(r, UserRole) else r for r in roles]:
                abort(403)
            return f(*args, **kwargs)
        return decorated_function
    return decorator


def admin_required(f):
    return role_required(UserRole.ADMIN)(f)


def teacher_required(f):
    return role_required(UserRole.TEACHER, UserRole.ADMIN)(f)


def student_required(f):
    return role_required(UserRole.STUDENT)(f)
