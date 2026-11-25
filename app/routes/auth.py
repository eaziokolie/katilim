from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user
from app.ext import db
from app.models.user import User, UserRole
from app.models.academic import StudentProfile
from app.forms.auth_forms import LoginForm, StudentRegisterForm, ChangePasswordForm
from app.services.audit_service import log_action

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')


@auth_bp.route('/login', methods=['GET', 'POST'])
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
            if next_page and next_page.startswith('/'):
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
    if form.validate_on_submit():
        user = User(
            username=form.username.data.strip().lower(),
            email=form.email.data.strip().lower(),
            first_name=form.first_name.data.strip(),
            last_name=form.last_name.data.strip(),
            role=UserRole.STUDENT.value,
            is_active=True
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.flush()

        profile = StudentProfile(
            user_id=user.id,
            student_index_number=form.student_index_number.data.strip(),
            group_name=form.group_name.data.strip(),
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
    log_action('USER_LOGOUT', target_type='User', target_id=current_user.id, details=f"User {username} logged out.")
    logout_user()
    flash('You have been logged out safely.', 'info')
    return redirect(url_for('auth.login'))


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
