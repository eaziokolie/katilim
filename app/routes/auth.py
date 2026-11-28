from datetime import datetime, timezone
from email.message import EmailMessage
import smtplib
from urllib.parse import urlparse
from flask import Blueprint, render_template, redirect, url_for, flash, request, current_app, session
from flask_login import login_user, logout_user, login_required, current_user
from app.ext import db, limiter
from app.models.user import User, UserRole
from app.models.academic import StudentProfile
from app.forms.auth_forms import LoginForm, StudentRegisterForm, ChangePasswordForm, PasswordResetRequestForm, PasswordResetForm
from app.routes.main import LEGAL_DOC_VERSION
from app.services.audit_service import log_action

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')
portal_bp = Blueprint('portal', __name__)


def _is_safe_next_url(target: str) -> bool:
    """Allow only relative in-app paths and reject protocol-relative or external URLs."""
    if not target or not target.startswith('/') or target.startswith('//'):
        return False
    parsed = urlparse(target)
    return parsed.scheme == '' and parsed.netloc == ''


@auth_bp.route('/login', methods=['GET', 'POST'])
@limiter.limit(lambda: current_app.config.get('RATELIMIT_LOGIN', '10 per minute'))
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))

    form = LoginForm()
    if form.validate_on_submit():
        login_input = form.login.data.strip()
        user = User.query.filter(
            (User.username.ilike(login_input)) | (User.email.ilike(login_input))
        ).first()

        if user and user.check_password(form.password.data):
            if not user.is_active:
                flash('This account is disabled. Please contact the administrator.', 'danger')
                return render_template('auth/login.html', form=form)

            login_user(user, remember=form.remember_me.data)
            log_action('USER_LOGIN', target_type='User', target_id=user.id, details=f"User {user.username} logged in successfully.")
            flash(f'Welcome back, {user.first_name}!', 'success')

            next_page = request.args.get('next')
            if _is_safe_next_url(next_page):
                return redirect(next_page)

            if user.role == UserRole.ADMIN.value:
                return redirect(url_for('admin.dashboard'))
            elif user.role == UserRole.TEACHER.value:
                return redirect(url_for('teacher.dashboard'))
            else:
                return redirect(url_for('student.dashboard'))
        else:
            flash('Invalid username/email or password.', 'danger')

    return render_template('auth/login.html', form=form)


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """Student self-registration endpoint."""
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))

    form = StudentRegisterForm()
    from app.services.academic_constants import get_available_courses, get_available_years, get_available_groups
    form.course.choices = [(c, c) for c in get_available_courses()]
    form.academic_year.choices = [(f'Year {y}', f'Year {y}') for y in get_available_years()]
    form.group_name.choices = [(g, g) for g in get_available_groups()]
    if form.validate_on_submit():
        user = User(
            username=form.username.data.strip().lower(),
            email=form.email.data.strip().lower(),
            first_name=form.first_name.data.strip(),
            last_name=form.last_name.data.strip(),
            role=UserRole.STUDENT.value,
            is_active=True,
            legal_acknowledged_version=LEGAL_DOC_VERSION,
            legal_acknowledged_at=datetime.now(timezone.utc),
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.flush()

        profile = StudentProfile(
            user_id=user.id,
            student_index_number=form.student_index_number.data.strip(),
            course=form.course.data,
            academic_year=int(form.academic_year.data.split()[-1]) if form.academic_year.data.split()[-1].isdigit() else 1,
            group_name=form.group_name.data,
            year_of_study=1
        )
        db.session.add(profile)
        db.session.commit()

        log_action('STUDENT_SELF_REGISTER', target_type='User', target_id=user.id,
                   details=f"Registered student {user.username} (Index: {profile.student_index_number}).")

        flash('Your student account has been created successfully. You can now log in.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/register.html', form=form)


@auth_bp.route('/logout')
@login_required
def logout():
    username = current_user.username
    role = current_user.role
    log_action('USER_LOGOUT', target_type='User', target_id=current_user.id, details=f"User {username} logged out.")
    logout_user()
    session.clear()
    flash('You have been logged out safely.', 'info')
    # Redirect to the appropriate portal login based on role
    if role == UserRole.ADMIN.value:
        return redirect(url_for('portal.admin_login'))
    elif role == UserRole.TEACHER.value:
        return redirect(url_for('portal.teacher_login'))
    else:
        return redirect(url_for('portal.student_login'))


@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    password_form = ChangePasswordForm()

    if password_form.validate_on_submit():
        if not current_user.check_password(password_form.old_password.data):
            flash('Current password incorrect.', 'danger')
        else:
            current_user.set_password(password_form.new_password.data)
            db.session.commit()
            log_action('PASSWORD_CHANGE', target_type='User', target_id=current_user.id, details="User changed their password.")
            flash('Your password has been updated successfully.', 'success')
            return redirect(url_for('auth.profile'))

    return render_template('auth/profile.html', user=current_user, password_form=password_form)
def _send_password_reset_email(user: User, reset_url: str) -> bool:
    """Send password reset email via SMTP when MAIL_SERVER is configured; log link only in debug mode."""
    mail_server = current_app.config.get('MAIL_SERVER')
    if not mail_server:
        if current_app.debug:
            current_app.logger.info(f"[DEV ONLY] Password reset link for {user.username}: {reset_url}")
        else:
            current_app.logger.warning(f"Password reset requested for {user.username}, but MAIL_SERVER is not configured.")
        return False

    msg = EmailMessage()
    msg['Subject'] = 'KATILIM Password Reset'
    msg['From'] = current_app.config.get('MAIL_DEFAULT_SENDER', 'noreply@katilim.edu')
    msg['To'] = user.email
    msg.set_content(
        f"Hello {user.first_name},\n\n"
        f"Use the link below to reset your KATILIM password:\n{reset_url}\n\n"
        f"If you did not request this, you can safely ignore this message."
    )
    port = current_app.config.get('MAIL_PORT', 587)
    with smtplib.SMTP(mail_server, port, timeout=10) as server:
        if current_app.config.get('MAIL_USE_TLS', True):
            server.starttls()
        username = current_app.config.get('MAIL_USERNAME')
        password = current_app.config.get('MAIL_PASSWORD')
        if username and password:
            server.login(username, password)
        server.send_message(msg)
    return True


@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
@limiter.limit("5 per minute")
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))

    form = PasswordResetRequestForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.strip().lower()).first()
        if user:
            token = user.generate_password_reset_token(
                expires_in_minutes=current_app.config.get('PASSWORD_RESET_EXPIRY_MINUTES', 30)
            )
            reset_url = url_for('auth.reset_password', token=token, _external=True)
            try:
                _send_password_reset_email(user, reset_url)
            except Exception as exc:
                current_app.logger.warning(f"SMTP send failed for {user.username}: {exc}")
                if current_app.debug:
                    current_app.logger.info(f"[DEV ONLY] Password reset link for {user.username}: {reset_url}")
            log_action('PASSWORD_RESET_REQUEST', target_type='User', target_id=user.id, details=f"Password reset requested for {user.username}.")
        flash('If an account exists for that email, password reset instructions have been processed.', 'info')
        return redirect(url_for('auth.login'))

    return render_template('auth/forgot_password.html', form=form)


@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))

    user = User.verify_password_reset_token(token)
    if not user:
        flash('The password reset link is invalid or has expired.', 'danger')
        return redirect(url_for('auth.login'))

    form = PasswordResetForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        user.clear_password_reset_token()
        log_action('PASSWORD_RESET_COMPLETE', target_type='User', target_id=user.id, details=f"Password reset completed for {user.username}.")
        flash('Your password has been reset successfully. You can now log in with your new password.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/reset_password.html', form=form, token=token)

PORTAL_ROLE_MAP = {
    'student': (UserRole.STUDENT.value, 'student.dashboard'),
    'teacher': (UserRole.TEACHER.value, 'teacher.dashboard'),
    'admin': (UserRole.ADMIN.value, 'admin.dashboard'),
}


def _portal_login(portal_name):
    """Shared login logic for a specific portal. Returns a Flask response."""
    expected_role, dashboard_endpoint = PORTAL_ROLE_MAP[portal_name]

    if current_user.is_authenticated:
        if current_user.role == expected_role:
            return redirect(url_for(dashboard_endpoint))
        logout_user()
        session.clear()
        flash('You were logged out because your role does not match this portal.', 'warning')

    form = LoginForm()
    if form.validate_on_submit():
        login_input = form.login.data.strip()
        user = User.query.filter(
            (User.username.ilike(login_input)) | (User.email.ilike(login_input))
        ).first()

        if not user or not user.check_password(form.password.data):
            flash('Invalid username/email or password.', 'danger')
            return render_template('auth/login.html', form=form, portal=portal_name)

        if not user.is_active:
            flash('This account is disabled. Please contact the administrator.', 'danger')
            return render_template('auth/login.html', form=form, portal=portal_name)

        if user.role != expected_role:
            flash('Access denied. This account is not authorized for the '
                  + portal_name.title() + ' Portal. Please use the correct portal for your role.', 'danger')
            log_action('PORTAL_LOGIN_REJECTED', target_type='User', target_id=user.id,
                       details='User ' + user.username + ' (role=' + user.role + ') attempted login via ' + portal_name + ' portal.')
            return render_template('auth/login.html', form=form, portal=portal_name)

        login_user(user, remember=form.remember_me.data)
        session['portal'] = portal_name
        session['user_role'] = user.role
        log_action('USER_LOGIN', target_type='User', target_id=user.id,
                   details='User ' + user.username + ' logged in via ' + portal_name + ' portal.')
        flash('Welcome back, ' + user.first_name + '!', 'success')

        next_page = request.args.get('next')
        if _is_safe_next_url(next_page) and portal_name in next_page:
            return redirect(next_page)
        return redirect(url_for(dashboard_endpoint))

    return render_template('auth/login.html', form=form, portal=portal_name)


@portal_bp.route('/student/login', methods=['GET', 'POST'])
@limiter.limit(lambda: current_app.config.get('RATELIMIT_LOGIN', '10 per minute'))
def student_login():
    return _portal_login('student')


@portal_bp.route('/teacher/login', methods=['GET', 'POST'])
@limiter.limit(lambda: current_app.config.get('RATELIMIT_LOGIN', '10 per minute'))
def teacher_login():
    return _portal_login('teacher')


@portal_bp.route('/admin/login', methods=['GET', 'POST'])
@limiter.limit(lambda: current_app.config.get('RATELIMIT_LOGIN', '10 per minute'))
def admin_login():
    return _portal_login('admin')
