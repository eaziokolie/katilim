from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required
from app.ext import db
from app.models.user import User, UserRole
from app.models.academic import AcademicTerm, Course, Enrollment, StudentProfile
from app.models.attendance import AttendanceSession, AttendanceRecord, CorrectionRequest
from app.models.audit import AuditLog, SystemSetting
from app.forms.admin_forms import UserCreateForm, UserEditForm, TermForm, CourseForm, EnrollmentForm
from app.routes.auth_decorators import admin_required
from app.services.audit_service import log_action

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')


@admin_bp.before_request
@login_required
@admin_required
def require_admin():
    pass


@admin_bp.route('/dashboard')
def dashboard():
    stats = {
        'total_users': User.query.count(),
        'students_count': User.query.filter_by(role=UserRole.STUDENT.value).count(),
        'teachers_count': User.query.filter_by(role=UserRole.TEACHER.value).count(),
        'courses_count': Course.query.filter_by(is_active=True).count(),
        'sessions_count': AttendanceSession.query.count(),
        'pending_corrections': CorrectionRequest.query.filter_by(status='pending').count()
    }
    recent_logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(8).all()
    recent_courses = Course.query.order_by(Course.created_at.desc()).limit(5).all()
    current_term = AcademicTerm.query.filter_by(is_current=True).first()

    return render_template('admin/dashboard.html',
                           stats=stats,
                           recent_logs=recent_logs,
                           recent_courses=recent_courses,
                           current_term=current_term)


@admin_bp.route('/users')
def users_list():
    role_filter = request.args.get('role', '')
    query = User.query

    if role_filter in [r.value for r in UserRole]:
        query = query.filter_by(role=role_filter)

    users = query.order_by(User.last_name.asc()).all()
    return render_template('admin/users_list.html', users=users, role_filter=role_filter)


@admin_bp.route('/users/new', methods=['GET', 'POST'])
def user_create():
    form = UserCreateForm()
    if form.validate_on_submit():
        user = User(
            username=form.username.data.strip().lower(),
            email=form.email.data.strip().lower(),
            first_name=form.first_name.data.strip(),
            last_name=form.last_name.data.strip(),
            role=form.role.data,
            is_active=form.is_active.data
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.flush()

        if user.role == UserRole.STUDENT.value:
            index_num = form.student_index_number.data.strip() if form.student_index_number.data else f"STU{user.id:04d}"
            group = form.group_name.data.strip() if form.group_name.data else 'IT-2026'
            profile = StudentProfile(
                user_id=user.id,
                student_index_number=index_num,
                group_name=group
            )
            db.session.add(profile)

        db.session.commit()
        log_action('CREATE_USER', target_type='User', target_id=user.id,
                   details=f"Created user {user.username} with role {user.role}.")
        flash(f"User {user.username} successfully created.", 'success')
        return redirect(url_for('admin.users_list'))

    return render_template('admin/user_form.html', form=form, title='Add New User')


@admin_bp.route('/users/<int:user_id>/edit', methods=['GET', 'POST'])
def user_edit(user_id):
    user = db.get_or_404(User, user_id)
    form = UserEditForm(obj=user)

    if form.validate_on_submit():
        user.username = form.username.data.strip().lower()
        user.email = form.email.data.strip().lower()
        user.first_name = form.first_name.data.strip()
        user.last_name = form.last_name.data.strip()
        user.role = form.role.data
        user.is_active = form.is_active.data

        if form.new_password.data:
            user.set_password(form.new_password.data)

        if user.role == UserRole.STUDENT.value:
            if not user.student_profile:
                profile = StudentProfile(
                    user_id=user.id,
                    student_index_number=form.student_index_number.data.strip() if form.student_index_number.data else f"STU{user.id:04d}",
                    group_name=form.group_name.data.strip() if form.group_name.data else 'IT-2026'
                )
                db.session.add(profile)
            else:
                if form.student_index_number.data:
                    user.student_profile.student_index_number = form.student_index_number.data.strip()
                if form.group_name.data:
                    user.student_profile.group_name = form.group_name.data.strip()

        db.session.commit()
        log_action('UPDATE_USER', target_type='User', target_id=user.id, details=f"Updated user {user.username}.")
        flash(f"User {user.username} updated successfully.", 'success')
        return redirect(url_for('admin.users_list'))

    # Pre-fill student profile fields
    if request.method == 'GET' and user.student_profile:
        form.student_index_number.data = user.student_profile.student_index_number
        form.group_name.data = user.student_profile.group_name

    return render_template('admin/user_form.html', form=form, title=f"Edit User: {user.username}", user=user)


@admin_bp.route('/users/<int:user_id>/toggle-status', methods=['POST'])
def user_toggle_status(user_id):
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash("You cannot deactivate your own administrative account.", "danger")
        return redirect(url_for('admin.users_list'))

    user.is_active = not user.is_active
    db.session.commit()
    status_str = "activated" if user.is_active else "deactivated"
    log_action('TOGGLE_USER_STATUS', target_type='User', target_id=user.id, details=f"User {user.username} {status_str}.")
    flash(f"User {user.username} has been {status_str}.", 'info')
    return redirect(url_for('admin.users_list'))


@admin_bp.route('/terms', methods=['GET', 'POST'])
def terms():
    form = TermForm()
    if form.validate_on_submit():
        if form.is_current.data:
            # Set other terms to is_current=False
            AcademicTerm.query.update({AcademicTerm.is_current: False})

        term = AcademicTerm(
            name=form.name.data.strip(),
            start_date=form.start_date.data,
            end_date=form.end_date.data,
            is_current=form.is_current.data
        )
        db.session.add(term)
        db.session.commit()
        log_action('CREATE_TERM', target_type='AcademicTerm', target_id=term.id, details=f"Created academic term {term.name}.")
        flash(f"Academic term '{term.name}' created.", 'success')
        return redirect(url_for('admin.terms'))

    all_terms = AcademicTerm.query.order_by(AcademicTerm.start_date.desc()).all()
    return render_template('admin/terms.html', terms=all_terms, form=form)


@admin_bp.route('/courses', methods=['GET', 'POST'])
def courses():
    form = CourseForm()
    terms = AcademicTerm.query.order_by(AcademicTerm.start_date.desc()).all()
    teachers = User.query.filter_by(role=UserRole.TEACHER.value, is_active=True).order_by(User.last_name.asc()).all()

    form.term_id.choices = [(t.id, t.name) for t in terms]
    form.teacher_id.choices = [(0, '-- None (Assign Later) --')] + [(t.id, f"{t.full_name} ({t.email})") for t in teachers]

    if form.validate_on_submit():
        course = Course(
            code=form.code.data.strip().upper(),
            name=form.name.data.strip(),
            description=form.description.data.strip() if form.description.data else None,
            term_id=form.term_id.data,
            teacher_id=form.teacher_id.data if form.teacher_id.data != 0 else None,
            is_active=form.is_active.data
        )
        db.session.add(course)
        db.session.commit()
        log_action('CREATE_COURSE', target_type='Course', target_id=course.id, details=f"Created course {course.code} - {course.name}.")
        flash(f"Course '{course.code}' created successfully.", 'success')
        return redirect(url_for('admin.courses'))

    all_courses = Course.query.order_by(Course.code.asc()).all()
    return render_template('admin/courses.html', courses=all_courses, form=form)


@admin_bp.route('/courses/<int:course_id>/enroll', methods=['GET', 'POST'])
def course_enrollments(course_id):
    course = db.get_or_404(Course, course_id)
    form = EnrollmentForm()

    # Get students not yet enrolled
    enrolled_student_ids = [e.student_id for e in course.enrollments.all()]
    available_students = StudentProfile.query.filter(~StudentProfile.id.in_(enrolled_student_ids)).all() if enrolled_student_ids else StudentProfile.query.all()

    form.student_id.choices = [(s.id, f"{s.user.full_name} (Index: {s.student_index_number}, Group: {s.group_name})") for s in available_students]

    if form.validate_on_submit():
        student_id = form.student_id.data
        enrollment = Enrollment(student_id=student_id, course_id=course.id)
        db.session.add(enrollment)
        db.session.commit()

        student = db.session.get(StudentProfile, student_id)
        log_action('ENROLL_STUDENT', target_type='Enrollment', target_id=enrollment.id,
                   details=f"Enrolled student {student.user.full_name} in {course.code}.")
        flash(f"Enrolled {student.user.full_name} in {course.name}.", 'success')
        return redirect(url_for('admin.course_enrollments', course_id=course.id))

    enrollments = course.enrollments.all()
    return render_template('admin/course_enrollments.html', course=course, enrollments=enrollments, form=form, available_students=available_students)


@admin_bp.route('/courses/<int:course_id>/unenroll/<int:enrollment_id>', methods=['POST'])
def course_unenroll(course_id, enrollment_id):
    enrollment = Enrollment.query.filter_by(id=enrollment_id, course_id=course_id).first_or_404()
    student_name = enrollment.student_profile.user.full_name
    course_code = enrollment.course.code

    db.session.delete(enrollment)
    db.session.commit()
    log_action('UNENROLL_STUDENT', target_type='Enrollment', target_id=enrollment_id,
               details=f"Unenrolled student {student_name} from {course_code}.")
    flash(f"Student {student_name} has been removed from this course.", 'info')
    return redirect(url_for('admin.course_enrollments', course_id=course_id))


@admin_bp.route('/audit-logs')
def audit_logs():
    page = request.args.get('page', 1, type=int)
    logs_pagination = AuditLog.query.order_by(AuditLog.created_at.desc()).paginate(page=page, per_page=20)
    return render_template('admin/audit_logs.html', logs=logs_pagination)


@admin_bp.route('/settings', methods=['GET', 'POST'])
def settings():
    if request.method == 'POST':
        for key in request.form:
            if key != 'csrf_token':
                setting = SystemSetting.query.filter_by(key=key).first()
                if not setting:
                    setting = SystemSetting(key=key, value=request.form[key])
                    db.session.add(setting)
                else:
                    setting.value = request.form[key]
        db.session.commit()
        log_action('UPDATE_SETTINGS', details="Administrator updated institutional settings.")
        flash("Institutional settings updated successfully.", 'success')
        return redirect(url_for('admin.settings'))

    all_settings = SystemSetting.query.all()
    settings_dict = {s.key: s.value for s in all_settings}
    return render_template('admin/settings.html', settings=settings_dict)
