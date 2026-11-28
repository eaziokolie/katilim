from flask import Blueprint, render_template, redirect, url_for, flash, request, current_app, abort
from flask_login import login_required, current_user
import csv
import io
from sqlalchemy import or_
from app.ext import db
from app.models.user import User, UserRole
from app.models.academic import AcademicTerm, Course, Enrollment, StudentProfile, TeacherGroupAssignment
from app.models.attendance import AttendanceSession, AttendanceRecord, CorrectionRequest
from app.models.audit import AuditLog, SystemSetting
from app.forms.admin_forms import UserCreateForm, UserEditForm, TermForm, CourseForm, EnrollmentForm
from app.routes.auth_decorators import admin_required
from app.services.academic_constants import (
    STANDARD_COURSES,
    STANDARD_YEARS,
    STANDARD_GROUPS,
    get_available_courses,
    get_available_years,
    get_available_groups,
    add_available_group,
)
from app.services.attendance_service import sync_student_course_enrollment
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
        'pending_corrections': CorrectionRequest.query.filter_by(status='pending').count(),
        'teacher_assignments_count': TeacherGroupAssignment.query.count(),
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
    role_filter = request.args.get('role', '').strip()
    course_filter = request.args.get('course', '').strip()
    year_filter = request.args.get('academic_year', type=int)
    group_filter = request.args.get('group_name', '').strip()
    search = request.args.get('search', '').strip()
    page = request.args.get('page', 1, type=int)
    per_page = current_app.config.get('ITEMS_PER_PAGE', 15)

    available_courses = get_available_courses()
    available_years = get_available_years()
    available_groups = get_available_groups()

    # Build course+year -> groups mapping from actual student/teacher assignments
    groups_by_course_year = {}
    for sp_course, sp_year, sp_group in db.session.query(
        StudentProfile.course, StudentProfile.academic_year, StudentProfile.group_name
    ).distinct().all():
        if sp_course and sp_year and sp_group:
            key = f"{sp_course}||{sp_year}"
            groups_by_course_year.setdefault(key, set()).add(sp_group)
    for ta_course, ta_year, ta_group in db.session.query(
        TeacherGroupAssignment.course, TeacherGroupAssignment.academic_year, TeacherGroupAssignment.group_name
    ).distinct().all():
        if ta_course and ta_year and ta_group:
            key = f"{ta_course}||{ta_year}"
            groups_by_course_year.setdefault(key, set()).add(ta_group)
    groups_by_course_year = {k: sorted(v) for k, v in groups_by_course_year.items()}

    # Scope Group dropdown options to the selected course & academic year when present
    if course_filter and year_filter:
        scoped_groups = groups_by_course_year.get(f"{course_filter}||{year_filter}") or available_groups
    elif course_filter:
        found = set()
        for k, vals in groups_by_course_year.items():
            if k.startswith(f"{course_filter}||"):
                found.update(vals)
        scoped_groups = sorted(found) if found else available_groups
    elif year_filter:
        found = set()
        for k, vals in groups_by_course_year.items():
            if k.endswith(f"||{year_filter}"):
                found.update(vals)
        scoped_groups = sorted(found) if found else available_groups
    else:
        scoped_groups = available_groups

    query = User.query.outerjoin(StudentProfile, StudentProfile.user_id == User.id)

    if role_filter in [r.value for r in UserRole]:
        query = query.filter(User.role == role_filter)

    if course_filter or year_filter or group_filter:
        student_conds = [StudentProfile.id.isnot(None)]
        teacher_conds = []
        if course_filter:
            student_conds.append(StudentProfile.course == course_filter)
            teacher_conds.append(TeacherGroupAssignment.course == course_filter)
        if year_filter in STANDARD_YEARS:
            student_conds.append(StudentProfile.academic_year == year_filter)
            teacher_conds.append(TeacherGroupAssignment.academic_year == year_filter)
        if group_filter:
            student_conds.append(StudentProfile.group_name == group_filter)
            teacher_conds.append(TeacherGroupAssignment.group_name == group_filter)

        matching_teacher_ids = [
            row[0] for row in db.session.query(TeacherGroupAssignment.teacher_id)
            .filter(*teacher_conds).distinct().all()
        ] if teacher_conds else []

        if role_filter == UserRole.STUDENT.value:
            query = query.filter(*student_conds)
        elif role_filter == UserRole.TEACHER.value:
            query = query.filter(User.id.in_(matching_teacher_ids)) if matching_teacher_ids else query.filter(db.false())
        elif role_filter == UserRole.ADMIN.value:
            query = query.filter(db.false())
        else:
            teacher_match = User.id.in_(matching_teacher_ids) if matching_teacher_ids else db.false()
            query = query.filter(db.or_(db.and_(*student_conds), teacher_match))

    if search:
        search_like = f"%{search}%"
        full_name_expr = User.first_name + ' ' + User.last_name
        query = query.filter(
            db.or_(
                User.username.ilike(search_like),
                User.email.ilike(search_like),
                User.first_name.ilike(search_like),
                User.last_name.ilike(search_like),
                full_name_expr.ilike(search_like),
                StudentProfile.student_index_number.ilike(search_like),
            )
        )

    users_pagination = query.order_by(User.last_name.asc(), User.first_name.asc()).paginate(page=page, per_page=per_page)
    return render_template(
        'admin/users_list.html',
        users=users_pagination.items,
        pagination=users_pagination,
        role_filter=role_filter,
        course_filter=course_filter,
        year_filter=year_filter,
        group_filter=group_filter,
        search=search,
        courses=available_courses,
        years=available_years,
        groups=scoped_groups,
        all_groups=available_groups,
        groups_by_course_year=groups_by_course_year,
    )


@admin_bp.route('/users/new', methods=['GET', 'POST'])
def user_create():
    form = UserCreateForm()
    available_courses = get_available_courses()
    available_years = get_available_years()
    available_groups = get_available_groups()
    form.course.choices = [('', '-- None --')] + [(c, c) for c in available_courses]
    form.academic_year.choices = [('', '-- None --')] + [(f'Year {y}', f'Year {y}') for y in available_years]
    form.group_name.choices = [('', '-- None --')] + [(g, g) for g in available_groups]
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
            if StudentProfile.query.filter_by(student_index_number=index_num).first():
                db.session.rollback()
                flash(f"Student index number '{index_num}' already exists. Please use a unique value.", 'danger')
                return render_template('admin/user_form.html', form=form, title='Add New User')
            group = form.group_name.data.strip() if form.group_name.data in available_groups else 'Group 1'
            profile = StudentProfile(
                user_id=user.id,
                student_index_number=index_num,
                course=form.course.data if form.course.data in available_courses else None,
                academic_year=int(form.academic_year.data.split()[-1]) if form.academic_year.data and form.academic_year.data.split()[-1].isdigit() else 1,
                group_name=group
            )
            db.session.add(profile)
            db.session.flush()
            sync_student_course_enrollment(profile)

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
    available_courses = get_available_courses()
    available_years = get_available_years()
    available_groups = get_available_groups()
    form.course.choices = [('', '-- None --')] + [(c, c) for c in available_courses]
    form.academic_year.choices = [('', '-- None --')] + [(f'Year {y}', f'Year {y}') for y in available_years]
    form.group_name.choices = [('', '-- None --')] + [(g, g) for g in available_groups]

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
                    course=form.course.data or None,
                    academic_year=int(form.academic_year.data.split()[-1]) if form.academic_year.data and form.academic_year.data.split()[-1].isdigit() else None,
                    group_name=form.group_name.data or None
                )
                db.session.add(profile)
                db.session.flush()
                sync_student_course_enrollment(profile)
            else:
                if form.student_index_number.data:
                    user.student_profile.student_index_number = form.student_index_number.data.strip()
                if form.course.data:
                    user.student_profile.course = form.course.data
                if form.academic_year.data:
                    yr = form.academic_year.data.split()[-1]
                    if yr.isdigit():
                        user.student_profile.academic_year = int(yr)
                if form.group_name.data:
                    user.student_profile.group_name = form.group_name.data
                sync_student_course_enrollment(user.student_profile)

        db.session.commit()
        log_action('UPDATE_USER', target_type='User', target_id=user.id, details=f"Updated user {user.username}.")
        flash(f"User {user.username} updated successfully.", 'success')
        return redirect(url_for('admin.users_list'))

    # Pre-fill student profile fields
    if request.method == 'GET' and user.student_profile:
        form.student_index_number.data = user.student_profile.student_index_number
        form.course.data = user.student_profile.course
        form.academic_year.data = f"Year {user.student_profile.academic_year}" if user.student_profile.academic_year else None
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


@admin_bp.route('/users/<int:user_id>/delete-permanent', methods=['POST'])
def user_delete_permanent(user_id):
    """Permanently delete a user account while preserving historical attendance sessions and audit logs."""
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash("You cannot permanently delete your own administrative account.", "danger")
        return redirect(url_for('admin.users_list'))

    username = user.username
    full_name = user.full_name
    role = user.role

    # Preserve historical student attendance records with a read-only snapshot before removing the account
    if user.student_profile:
        sp = user.student_profile
        AttendanceRecord.query.filter_by(student_id=sp.id).update(
            {
                AttendanceRecord.student_id: None,
                AttendanceRecord.archived_student_name: full_name,
                AttendanceRecord.archived_index_number: sp.student_index_number,
                AttendanceRecord.archived_group_name: sp.group_name,
            },
            synchronize_session=False,
        )

    # Preserve historical sessions, attendance records, reviews, courses, and audit logs by detaching references
    Course.query.filter_by(teacher_id=user.id).update({Course.teacher_id: None}, synchronize_session=False)
    AttendanceSession.query.filter_by(teacher_id=user.id).update({AttendanceSession.teacher_id: None}, synchronize_session=False)
    AttendanceRecord.query.filter_by(marked_by_user_id=user.id).update({AttendanceRecord.marked_by_user_id: None}, synchronize_session=False)
    CorrectionRequest.query.filter_by(reviewed_by_id=user.id).update({CorrectionRequest.reviewed_by_id: None}, synchronize_session=False)
    AuditLog.query.filter_by(user_id=user.id).update({AuditLog.user_id: None}, synchronize_session=False)
    TeacherGroupAssignment.query.filter_by(teacher_id=user.id).delete(synchronize_session=False)

    # Deleting User removes student_profile, enrollments, and correction requests while keeping detached AttendanceRecords
    db.session.delete(user)
    db.session.commit()

    log_action(
        'DELETE_USER_PERMANENT',
        target_type='User',
        target_id=user_id,
        details=f"Permanently deleted {role} account '{full_name}' (@{username})."
    )
    flash(f"Account '{full_name}' (@{username}) has been permanently deleted.", 'warning')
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
    return render_template(
        'admin/course_enrollments.html',
        course=course,
        enrollments=enrollments,
        form=form,
        available_students=available_students,
        years=get_available_years(),
        groups=get_available_groups(),
        available_courses=get_available_courses(),
    )


@admin_bp.route('/courses/<int:course_id>/enroll-group', methods=['POST'])
def course_enroll_group(course_id):
    """Bulk enroll all students matching a specific Academic Year and Group (and optional program) into a course."""
    course = db.get_or_404(Course, course_id)
    academic_year = request.form.get('academic_year', type=int)
    group_name = request.form.get('group_name', '').strip()
    program_course = request.form.get('program_course', '').strip()

    available_groups = get_available_groups()
    if academic_year not in STANDARD_YEARS or group_name not in available_groups:
        flash("Please select a valid academic year and group.", "danger")
        return redirect(url_for('admin.course_enrollments', course_id=course.id))

    query = StudentProfile.query.filter_by(
        academic_year=academic_year,
        group_name=group_name,
    )
    if program_course:
        query = query.filter(StudentProfile.course == program_course)

    matching_students = query.all()
    if not matching_students:
        scope_label = f"{program_course} / " if program_course else ""
        flash(f"No students found in {scope_label}Year {academic_year} / {group_name}.", "warning")
        return redirect(url_for('admin.course_enrollments', course_id=course.id))

    existing_map = {e.student_id: e for e in course.enrollments.all()}
    enrolled_count = 0
    already_count = 0

    for sp in matching_students:
        existing = existing_map.get(sp.id)
        if existing:
            if not existing.is_active:
                existing.is_active = True
                enrolled_count += 1
            else:
                already_count += 1
        else:
            db.session.add(Enrollment(student_id=sp.id, course_id=course.id, is_active=True))
            enrolled_count += 1

    db.session.commit()
    log_action(
        'BULK_ENROLL_GROUP',
        target_type='Course',
        target_id=course.id,
        details=f"Enrolled {enrolled_count} student(s) from Year {academic_year} {group_name}"
                + (f" ({program_course})" if program_course else "")
                + f" into {course.code} ({already_count} already enrolled)."
    )

    if enrolled_count > 0:
        flash(
            f"Enrolled {enrolled_count} student{'s' if enrolled_count != 1 else ''} from Year {academic_year} / {group_name} into {course.code}"
            + (f" ({already_count} already enrolled)." if already_count else "."),
            "success"
        )
    else:
        flash(f"All {already_count} students in Year {academic_year} / {group_name} are already enrolled in {course.code}.", "info")

    return redirect(url_for('admin.course_enrollments', course_id=course.id))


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
    action_filter = request.args.get('action', '').strip()
    search = request.args.get('search', '').strip()

    query = AuditLog.query.outerjoin(User, User.id == AuditLog.user_id)
    if action_filter:
        query = query.filter(AuditLog.action == action_filter)
    if search:
        like = f"%{search}%"
        query = query.filter(or_(
            AuditLog.action.ilike(like),
            AuditLog.details.ilike(like),
            AuditLog.target_type.ilike(like),
            AuditLog.ip_address.ilike(like),
            User.username.ilike(like),
            User.first_name.ilike(like),
            User.last_name.ilike(like),
        ))

    logs_pagination = query.order_by(AuditLog.created_at.desc()).paginate(page=page, per_page=20)
    distinct_actions = [
        row[0] for row in db.session.query(AuditLog.action).distinct().order_by(AuditLog.action.asc()).all()
        if row[0]
    ]
    return render_template(
        'admin/audit_logs.html',
        logs=logs_pagination,
        actions=distinct_actions,
        action_filter=action_filter,
        search=search,
    )


@admin_bp.route('/teacher-assignments', methods=['GET', 'POST'])
def teacher_assignments():
    """Unified Admin hub to view, filter, create, and remove all Teacher Group Assignments."""
    available_courses = get_available_courses()
    available_years = get_available_years()
    available_groups = get_available_groups()
    teachers = User.query.filter_by(role=UserRole.TEACHER.value).order_by(
        User.last_name.asc(), User.first_name.asc()
    ).all()

    if request.method == 'POST':
        teacher_id = request.form.get('teacher_id', type=int)
        course = request.form.get('course', '').strip()
        academic_year = request.form.get('academic_year', type=int)
        group_name = request.form.get('group_name', '').strip()
        subject = request.form.get('subject', '').strip() or None

        teacher = db.session.get(User, teacher_id) if teacher_id else None
        if not teacher or teacher.role != UserRole.TEACHER.value:
            flash('Please select a valid teacher.', 'danger')
        elif course not in available_courses or academic_year not in STANDARD_YEARS or group_name not in available_groups:
            flash('Please select a valid course, academic year, and group.', 'danger')
        else:
            existing = TeacherGroupAssignment.query.filter_by(
                teacher_id=teacher.id,
                course=course,
                academic_year=academic_year,
                group_name=group_name,
                subject=subject,
            ).first()
            if existing:
                flash('This teacher assignment already exists.', 'warning')
            else:
                assignment = TeacherGroupAssignment(
                    teacher_id=teacher.id,
                    course=course,
                    academic_year=academic_year,
                    group_name=group_name,
                    subject=subject,
                )
                db.session.add(assignment)
                db.session.commit()
                log_action(
                    'ASSIGN_TEACHER_GROUP',
                    target_type='TeacherGroupAssignment',
                    target_id=assignment.id,
                    details=f"Assigned {teacher.username} to {course} Year {academic_year} {group_name}"
                            + (f" ({subject})" if subject else "") + "."
                )
                flash(
                    f"Assigned {teacher.full_name} to {course} / Year {academic_year} / {group_name}"
                    + (f" ({subject})" if subject else "") + ".",
                    'success'
                )
        return redirect(url_for('admin.teacher_assignments'))

    teacher_filter = request.args.get('teacher_id', type=int)
    course_filter = request.args.get('course', '').strip()
    year_filter = request.args.get('academic_year', type=int)
    group_filter = request.args.get('group_name', '').strip()
    subject_filter = request.args.get('subject', '').strip()
    page = request.args.get('page', 1, type=int)

    query = TeacherGroupAssignment.query.join(User, User.id == TeacherGroupAssignment.teacher_id)
    if teacher_filter:
        query = query.filter(TeacherGroupAssignment.teacher_id == teacher_filter)
    if course_filter:
        query = query.filter(TeacherGroupAssignment.course == course_filter)
    if year_filter in STANDARD_YEARS:
        query = query.filter(TeacherGroupAssignment.academic_year == year_filter)
    if group_filter:
        query = query.filter(TeacherGroupAssignment.group_name == group_filter)
    if subject_filter:
        like = f"%{subject_filter}%"
        query = query.filter(or_(
            TeacherGroupAssignment.subject.ilike(like),
            User.first_name.ilike(like),
            User.last_name.ilike(like),
        ))

    pagination = query.order_by(
        TeacherGroupAssignment.course.asc(),
        TeacherGroupAssignment.academic_year.asc(),
        TeacherGroupAssignment.group_name.asc(),
        User.last_name.asc(),
    ).paginate(page=page, per_page=20)

    return render_template(
        'admin/teacher_assignments.html',
        assignments=pagination.items,
        pagination=pagination,
        teachers=teachers,
        courses=available_courses,
        years=available_years,
        groups=available_groups,
        teacher_filter=teacher_filter,
        course_filter=course_filter,
        year_filter=year_filter,
        group_filter=group_filter,
        subject_filter=subject_filter,
    )


@admin_bp.route('/teacher-assignments/<int:assignment_id>/delete', methods=['POST'])
def teacher_assignment_delete(assignment_id):
    assignment = db.get_or_404(TeacherGroupAssignment, assignment_id)
    teacher_username = assignment.teacher.username if assignment.teacher else 'unknown'
    db.session.delete(assignment)
    db.session.commit()
    log_action(
        'REMOVE_TEACHER_GROUP',
        target_type='TeacherGroupAssignment',
        target_id=assignment_id,
        details=f"Removed group assignment from {teacher_username}."
    )
    flash('Teacher group assignment removed.', 'info')
    return redirect(url_for(
        'admin.teacher_assignments',
        teacher_id=request.form.get('filter_teacher', '') or None,
        course=request.form.get('filter_course', ''),
        academic_year=request.form.get('filter_year', '') or None,
        group_name=request.form.get('filter_group', ''),
        subject=request.form.get('filter_subject', ''),
    ))


@admin_bp.route('/teachers/<int:teacher_id>/groups', methods=['GET', 'POST'])
def teacher_groups(teacher_id):
    teacher = db.get_or_404(User, teacher_id)
    if teacher.role != UserRole.TEACHER.value:
        flash('User is not a teacher.', 'danger')
        return redirect(url_for('admin.users_list'))

    available_courses = get_available_courses()
    available_years = get_available_years()
    available_groups = get_available_groups()

    if request.method == 'POST':
        course = request.form.get('course', '').strip()
        academic_year = request.form.get('academic_year', type=int)
        group_name = request.form.get('group_name', '').strip()
        subject = request.form.get('subject', '').strip() or None

        if course in available_courses and academic_year in STANDARD_YEARS and group_name in available_groups:
            existing = TeacherGroupAssignment.query.filter_by(
                teacher_id=teacher.id, course=course, academic_year=academic_year, group_name=group_name, subject=subject
            ).first()
            if not existing:
                assignment = TeacherGroupAssignment(
                    teacher_id=teacher.id, course=course, academic_year=academic_year, group_name=group_name, subject=subject
                )
                db.session.add(assignment)
                db.session.commit()
                log_action('ASSIGN_TEACHER_GROUP', target_type='TeacherGroupAssignment', target_id=assignment.id,
                           details=f"Assigned {teacher.username} to {course} Year {academic_year} {group_name}" + (f" ({subject})" if subject else "") + ".")
                flash(f"Assigned {course} / Year {academic_year} / {group_name}" + (f" ({subject})" if subject else "") + f" to {teacher.full_name}.", 'success')
            else:
                flash('This assignment already exists.', 'warning')
        else:
            flash('Please select a valid course, academic year, and group.', 'danger')
        return redirect(url_for('admin.teacher_groups', teacher_id=teacher.id))

    assignments = TeacherGroupAssignment.query.filter_by(teacher_id=teacher.id).order_by(
        TeacherGroupAssignment.course, TeacherGroupAssignment.academic_year, TeacherGroupAssignment.group_name
    ).all()
    return render_template('admin/teacher_groups.html', teacher=teacher, assignments=assignments, courses=available_courses, years=available_years, groups=available_groups)


@admin_bp.route('/teachers/<int:teacher_id>/groups/<int:assignment_id>/remove', methods=['POST'])
def teacher_group_remove(teacher_id, assignment_id):
    teacher = db.get_or_404(User, teacher_id)
    assignment = db.get_or_404(TeacherGroupAssignment, assignment_id)
    if assignment.teacher_id != teacher.id:
        abort(403)
    db.session.delete(assignment)
    db.session.commit()
    log_action('REMOVE_TEACHER_GROUP', target_type='TeacherGroupAssignment', target_id=assignment_id,
               details=f"Removed group assignment from {teacher.username}.")
    flash('Group assignment removed.', 'info')
    return redirect(url_for('admin.teacher_groups', teacher_id=teacher.id))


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


@admin_bp.route('/import/students', methods=['GET', 'POST'])
def import_students():
    """Bulk import students from CSV."""
    if request.method == 'POST':
        if 'csv_file' not in request.files:
            flash("No CSV file uploaded.", "danger")
            return redirect(url_for('admin.import_students'))

        file = request.files['csv_file']
        if file.filename == '':
            flash("No file selected.", "danger")
            return redirect(url_for('admin.import_students'))

        if not file.filename.lower().endswith('.csv'):
            flash("Please upload a CSV file.", "danger")
            return redirect(url_for('admin.import_students'))

        stream = io.StringIO(file.stream.read().decode('UTF-8'), newline=None)
        reader = csv.DictReader(stream)

        required_columns = {'username', 'email', 'first_name', 'last_name', 'student_index_number'}
        if not required_columns.issubset(set(reader.fieldnames or [])):
            flash(f"CSV must contain columns: {', '.join(sorted(required_columns))}", "danger")
            return redirect(url_for('admin.import_students'))

        from werkzeug.security import generate_password_hash

        created = 0
        skipped = 0
        available_courses = set(get_available_courses())
        available_groups = set(get_available_groups())
        existing_usernames = {u[0] for u in db.session.query(User.username).all()}
        existing_emails = {u[0] for u in db.session.query(User.email).all()}
        existing_indices = {p[0] for p in db.session.query(StudentProfile.student_index_number).all()}
        courses_by_name = {c.name: c.id for c in Course.query.all()}
        password_hash_cache = {}

        for row in reader:
            username = (row.get('username') or '').strip().lower()
            email = (row.get('email') or '').strip().lower()
            if not username or not email:
                skipped += 1
                continue

            if username in existing_usernames or email in existing_emails:
                skipped += 1
                continue

            index_num = (row.get('student_index_number') or '').strip()
            if index_num and index_num in existing_indices:
                skipped += 1
                continue

            raw_password = row.get('password') or 'Student123!'
            if raw_password not in password_hash_cache:
                password_hash_cache[raw_password] = generate_password_hash(raw_password)

            user = User(
                username=username,
                email=email,
                first_name=(row.get('first_name') or '').strip(),
                last_name=(row.get('last_name') or '').strip(),
                role=UserRole.STUDENT.value,
                is_active=True,
                password_hash=password_hash_cache[raw_password]
            )
            db.session.add(user)
            db.session.flush()
            existing_usernames.add(username)
            existing_emails.add(email)

            raw_group = (row.get('group_name') or 'Group 1').strip()
            raw_year = row.get('academic_year') or row.get('year_of_study') or 1
            raw_course = (row.get('course') or 'Information Technology').strip()
            final_course = raw_course if raw_course in available_courses else 'Information Technology'
            final_year = int(raw_year) if str(raw_year).isdigit() and int(raw_year) in STANDARD_YEARS else 1
            final_group = raw_group if raw_group in available_groups else 'Group 1'
            final_index = index_num or f"STU{user.id:04d}"

            profile = StudentProfile(
                user_id=user.id,
                student_index_number=final_index,
                course=final_course,
                academic_year=final_year,
                group_name=final_group,
                year_of_study=final_year
            )
            db.session.add(profile)
            db.session.flush()
            existing_indices.add(final_index)

            matched_course_id = courses_by_name.get(final_course)
            if matched_course_id:
                db.session.add(Enrollment(student_id=profile.id, course_id=matched_course_id, is_active=True))

            created += 1

        db.session.commit()
        log_action('BULK_IMPORT_STUDENTS', details=f"Imported {created} students from CSV ({skipped} skipped/duplicates).")
        flash(f"Import complete: {created} students created, {skipped} skipped (duplicates or missing data).", 'success')
        return redirect(url_for('admin.users_list'))

    return render_template('admin/import_students.html')


@admin_bp.route('/groups/add', methods=['POST'])
def add_group():
    """Allow Admin to add any new group name dynamically."""
    group_name = request.form.get('group_name', '').strip()
    ok, msg = add_available_group(group_name)
    if ok:
        log_action('ADD_ACADEMIC_GROUP', details=f"Added academic group '{group_name}'.")
        flash(msg, 'success')
    else:
        flash(msg, 'warning')
    return redirect(url_for('admin.student_groups'))


@admin_bp.route('/groups', methods=['GET', 'POST'])
def student_groups():
    """Admin Student Group Management: filter, view rosters, and assign course/year/group."""
    available_courses = get_available_courses()
    available_years = get_available_years()
    available_groups = get_available_groups()

    if request.method == 'POST':
        profile_id = request.form.get('profile_id', type=int)
        course = request.form.get('course', '').strip()
        academic_year = request.form.get('academic_year', type=int)
        group_name = request.form.get('group_name', '').strip()

        profile = db.get_or_404(StudentProfile, profile_id)
        if course not in available_courses or academic_year not in STANDARD_YEARS or group_name not in available_groups:
            flash("Invalid assignment. Select a valid course, academic year, and group.", "danger")
        else:
            old_assignment = f"{profile.course} / Year {profile.academic_year} / {profile.group_name}"
            profile.course = course
            profile.academic_year = academic_year
            profile.year_of_study = academic_year
            profile.group_name = group_name
            sync_student_course_enrollment(profile)
            db.session.commit()

            new_assignment = f"{course} / Year {academic_year} / {group_name}"
            log_action(
                'ASSIGN_STUDENT_GROUP',
                target_type='StudentProfile',
                target_id=profile.id,
                details=f"Updated {profile.user.username} assignment from [{old_assignment}] to [{new_assignment}]."
            )
            flash(f"Updated {profile.user.full_name} ({profile.student_index_number}) to {new_assignment}.", "success")

        return redirect(url_for(
            'admin.student_groups',
            course=request.form.get('filter_course', ''),
            academic_year=request.form.get('filter_year', ''),
            group_name=request.form.get('filter_group', ''),
            search=request.form.get('filter_search', '')
        ))

    course_filter = request.args.get('course', '').strip()
    year_filter = request.args.get('academic_year', type=int)
    group_filter = request.args.get('group_name', '').strip()
    search = request.args.get('search', '').strip()

    query = StudentProfile.query.join(User).filter(User.role == UserRole.STUDENT.value)

    if course_filter in available_courses:
        query = query.filter(StudentProfile.course == course_filter)
    if year_filter in STANDARD_YEARS:
        query = query.filter(StudentProfile.academic_year == year_filter)
    if group_filter in available_groups:
        query = query.filter(StudentProfile.group_name == group_filter)
    if search:
        like = f"%{search}%"
        full_name_expr = User.first_name + ' ' + User.last_name
        query = query.filter(or_(
            User.first_name.ilike(like),
            User.last_name.ilike(like),
            full_name_expr.ilike(like),
            User.username.ilike(like),
            User.email.ilike(like),
            StudentProfile.student_index_number.ilike(like),
        ))

    page = request.args.get('page', 1, type=int)
    students_pagination = query.order_by(
        StudentProfile.course.asc(),
        StudentProfile.academic_year.asc(),
        StudentProfile.group_name.asc(),
        User.last_name.asc()
    ).paginate(page=page, per_page=25)

    return render_template(
        'admin/student_groups.html',
        students=students_pagination.items,
        pagination=students_pagination,
        courses=available_courses,
        years=available_years,
        groups=available_groups,
        course_filter=course_filter,
        year_filter=year_filter,
        group_filter=group_filter,
        search=search
    )


@admin_bp.route('/sessions')
def sessions_list():
    """Admin Attendance Session Management: view, filter, inspect, and delete any teacher's sessions."""
    from datetime import datetime as dt

    teacher_filter = request.args.get('teacher_id', type=int)
    course_filter = request.args.get('course', '').strip()
    subject_filter = request.args.get('subject', '').strip()
    year_filter = request.args.get('academic_year', type=int)
    group_filter = request.args.get('group_name', '').strip()
    date_filter = request.args.get('session_date', '').strip()
    status_filter = request.args.get('status', '').strip().lower()
    page = request.args.get('page', 1, type=int)
    per_page = current_app.config.get('ITEMS_PER_PAGE', 15)

    query = AttendanceSession.query.join(Course, Course.id == AttendanceSession.course_id)

    if teacher_filter:
        query = query.filter(AttendanceSession.teacher_id == teacher_filter)
    if course_filter:
        query = query.filter(Course.name == course_filter)
    if subject_filter:
        like = f"%{subject_filter}%"
        query = query.filter(or_(
            AttendanceSession.subject.ilike(like),
            AttendanceSession.title.ilike(like),
        ))
    if year_filter in STANDARD_YEARS:
        query = query.filter(AttendanceSession.academic_year == year_filter)
    if group_filter:
        query = query.filter(AttendanceSession.group_name == group_filter)
    if date_filter:
        try:
            parsed_date = dt.strptime(date_filter, '%Y-%m-%d').date()
            query = query.filter(AttendanceSession.session_date == parsed_date)
        except ValueError:
            pass
    if status_filter == 'open':
        query = query.filter(AttendanceSession.is_active == True)
    elif status_filter == 'closed':
        query = query.filter(AttendanceSession.is_active == False)

    sessions_pagination = query.order_by(
        AttendanceSession.session_date.desc(),
        AttendanceSession.created_at.desc()
    ).paginate(page=page, per_page=per_page)

    teachers = User.query.filter_by(role=UserRole.TEACHER.value).order_by(User.last_name.asc()).all()

    return render_template(
        'admin/sessions_list.html',
        sessions=sessions_pagination.items,
        pagination=sessions_pagination,
        teachers=teachers,
        courses=get_available_courses(),
        years=get_available_years(),
        groups=get_available_groups(),
        teacher_filter=teacher_filter,
        course_filter=course_filter,
        subject_filter=subject_filter,
        year_filter=year_filter,
        group_filter=group_filter,
        date_filter=date_filter,
        status_filter=status_filter,
    )


@admin_bp.route('/sessions/<int:session_id>/delete', methods=['POST'])
def session_delete(session_id):
    """Admin deletes any attendance session along with its related attendance records and disputes."""
    session = db.get_or_404(AttendanceSession, session_id)
    title = session.title
    course_name = session.course.name if session.course else ''
    teacher_name = session.teacher.full_name if session.teacher else 'Unknown'

    db.session.delete(session)
    db.session.commit()

    log_action(
        'ADMIN_DELETE_SESSION',
        target_type='AttendanceSession',
        target_id=session_id,
        details=f"Admin deleted attendance session '{title}' ({course_name}, Teacher: {teacher_name})."
    )
    flash(f"Attendance session '{title}' and its associated records were deleted.", 'info')
    return redirect(url_for('admin.sessions_list'))
