import random
from datetime import datetime, timezone, date, time
from flask import Blueprint, render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user
from app.ext import db
from app.models.user import User
from app.models.academic import Course, StudentProfile, Enrollment, AcademicTerm
from app.models.attendance import AttendanceSession, AttendanceRecord, CorrectionRequest, AttendanceStatus, SessionStatus, CorrectionStatus
from app.forms.attendance_forms import AttendanceSessionForm, AttendanceRecordEditForm, CorrectionReviewForm, PinCheckinForm
from app.routes.auth_decorators import teacher_required
from app.services.attendance_service import (
    populate_session_records,
    calculate_course_overview,
    mark_late_if_applicable,
    teacher_can_access_course,
    teacher_can_access_session,
)
from app.services.audit_service import log_action

teacher_bp = Blueprint('teacher', __name__, url_prefix='/teacher')


@teacher_bp.before_request
@login_required
@teacher_required
def require_teacher():
    pass


def verify_teacher_course_access(course: Course):
    """Teachers cannot access courses not assigned to them (unless Admin)."""
    if not teacher_can_access_course(current_user, course):
        abort(403)


def verify_teacher_session_access(session: AttendanceSession):
    """Teachers cannot access sessions they are not authorized to teach (unless Admin)."""
    if not teacher_can_access_session(current_user, session):
        abort(403)


@teacher_bp.route('/dashboard')
def dashboard():
    from app.models.academic import TeacherGroupAssignment

    if current_user.is_admin:
        assignments = []
        courses = Course.query.filter_by(is_active=True).all()
    else:
        assignments = TeacherGroupAssignment.query.filter_by(teacher_id=current_user.id).all()
        assigned_course_names = list({a.course for a in assignments})
        courses = Course.query.filter(
            Course.is_active == True,
            db.or_(
                Course.teacher_id == current_user.id,
                Course.name.in_(assigned_course_names) if assigned_course_names else db.false()
            )
        ).all()

    course_ids = [c.id for c in courses]

    # Active / currently open sessions accessible by this teacher
    candidate_active = AttendanceSession.query.filter(
        AttendanceSession.is_active == True,
        db.or_(
            AttendanceSession.teacher_id == current_user.id,
            AttendanceSession.course_id.in_(course_ids) if course_ids else db.false()
        )
    ).order_by(AttendanceSession.created_at.desc()).all()
    active_sessions = [s for s in candidate_active if teacher_can_access_session(current_user, s)]

    candidate_recent = AttendanceSession.query.filter(
        db.or_(
            AttendanceSession.teacher_id == current_user.id,
            AttendanceSession.course_id.in_(course_ids) if course_ids else db.false()
        )
    ).order_by(AttendanceSession.session_date.desc(), AttendanceSession.created_at.desc()).limit(20).all()
    recent_sessions = [s for s in candidate_recent if teacher_can_access_session(current_user, s)][:10]

    return render_template('teacher/dashboard.html',
                           courses=courses,
                           active_sessions=active_sessions,
                           recent_sessions=recent_sessions,
                           assignments=assignments)


@teacher_bp.route('/sessions/create', methods=['GET', 'POST'])
def session_create_from_group():
    from app.models.academic import TeacherGroupAssignment

    if current_user.is_admin:
        assignments = TeacherGroupAssignment.query.order_by(
            TeacherGroupAssignment.course, TeacherGroupAssignment.academic_year, TeacherGroupAssignment.group_name
        ).all()
    else:
        assignments = TeacherGroupAssignment.query.filter_by(teacher_id=current_user.id).order_by(
            TeacherGroupAssignment.course, TeacherGroupAssignment.academic_year, TeacherGroupAssignment.group_name
        ).all()

    if request.method == 'POST':
        assignment_id = request.form.get('assignment_id', type=int)
        subject = request.form.get('subject', '').strip()
        title = request.form.get('title', '').strip()
        room = request.form.get('room', '').strip() or 'Room 204'
        require_pin = request.form.get('require_pin') == '1'
        custom_pin = request.form.get('checkin_code', '').strip()

        if require_pin:
            if custom_pin:
                if not (custom_pin.isdigit() and len(custom_pin) == 4):
                    flash('Attendance code must be a 4-digit number.', 'danger')
                    return redirect(url_for('teacher.session_create_from_group'))
                pin_code = custom_pin
            else:
                pin_code = str(random.randint(1000, 9999))
        else:
            pin_code = None

        raw_date = request.form.get('session_date', '').strip()
        raw_start = request.form.get('start_time', '').strip()
        raw_end = request.form.get('end_time', '').strip()
        try:
            sess_date = datetime.strptime(raw_date, '%Y-%m-%d').date() if raw_date else date.today()
            sess_start = datetime.strptime(raw_start, '%H:%M').time() if raw_start else datetime.now().time().replace(second=0, microsecond=0)
            sess_end = datetime.strptime(raw_end, '%H:%M').time() if raw_end else time(23, 59)
        except ValueError:
            flash('Invalid date or time format.', 'danger')
            return redirect(url_for('teacher.session_create_from_group'))

        if not assignment_id:
            flash('Please select an assigned group.', 'danger')
            return redirect(url_for('teacher.session_create_from_group'))

        assignment = db.get_or_404(TeacherGroupAssignment, assignment_id)
        if not current_user.is_admin and assignment.teacher_id != current_user.id:
            abort(403)

        if not subject:
            subject = assignment.subject or assignment.course
        if not title:
            title = f"{subject} - {assignment.group_name}"

        # Find or create a course for this assignment (shared across teachers)
        course_code = assignment.course[:10].upper().replace(' ', '')
        course = Course.query.filter(
            (Course.name == assignment.course) | (Course.code == course_code)
        ).first()
        if not course:
            term = AcademicTerm.query.filter_by(is_current=True).first() or AcademicTerm.query.first()
            course = Course(
                code=course_code,
                name=assignment.course,
                term_id=term.id if term else 1,
                teacher_id=None
            )
            db.session.add(course)
            db.session.flush()

        session = AttendanceSession(
            course_id=course.id,
            teacher_id=current_user.id,
            academic_year=assignment.academic_year,
            group_name=assignment.group_name,
            subject=subject,
            title=title,
            session_date=sess_date,
            start_time=sess_start,
            end_time=sess_end,
            room=room,
            is_active=True,
            checkin_code=pin_code,
            status=SessionStatus.SCHEDULED.value
        )
        db.session.add(session)
        db.session.commit()

        # Populate roster strictly for course + academic_year + group_name
        count = populate_session_records(session, default_status=AttendanceStatus.ABSENT.value)

        log_action('POST_ATTENDANCE_SESSION', target_type='AttendanceSession', target_id=session.id,
                   details=f"Teacher {current_user.username} posted attendance session '{session.title}' ({subject}) for {assignment.course} Year {assignment.academic_year} {assignment.group_name}.")
        flash(f"Attendance session posted! {count} students loaded.", 'success')
        return redirect(url_for('teacher.session_take', session_id=session.id))

    return render_template(
        'teacher/session_create_group.html',
        assignments=assignments,
        today=date.today().strftime('%Y-%m-%d'),
        default_start=datetime.now().strftime('%H:%M'),
        default_end='23:59'
    )


@teacher_bp.route('/sessions/<int:session_id>/toggle-active', methods=['POST'])
def session_toggle_active(session_id):
    session = db.get_or_404(AttendanceSession, session_id)
    verify_teacher_session_access(session)

    session.is_active = not session.is_active
    db.session.commit()
    msg = "Session is now OPEN for student check-ins." if session.is_active else "Session is now CLOSED. No further student self-check-ins accepted."
    flash(msg, 'info')
    return redirect(url_for('teacher.session_take', session_id=session.id))


@teacher_bp.route('/sessions/<int:session_id>/delete', methods=['POST'])
def session_delete(session_id):
    """Allow the owning teacher (or an Admin) to delete an attendance session."""
    session = db.get_or_404(AttendanceSession, session_id)
    verify_teacher_session_access(session)

    title = session.title
    course_name = session.course.name if session.course else ''
    db.session.delete(session)
    db.session.commit()

    log_action(
        'DELETE_ATTENDANCE_SESSION',
        target_type='AttendanceSession',
        target_id=session_id,
        details=f"User {current_user.username} deleted attendance session '{title}' ({course_name})."
    )
    flash(f"Attendance session '{title}' has been deleted.", 'info')
    next_url = request.form.get('next', '').strip()
    if next_url and next_url.startswith('/'):
        return redirect(next_url)
    return redirect(url_for('teacher.dashboard'))


@teacher_bp.route('/sessions/<int:session_id>/take', methods=['GET', 'POST'])
def session_take(session_id):
    session = db.get_or_404(AttendanceSession, session_id)
    verify_teacher_session_access(session)

    # Ensure all enrolled students are in the session
    populate_session_records(session, default_status=AttendanceStatus.ABSENT.value)

    if request.method == 'POST':
        # Batch update attendance records if teacher manually edits
        records = session.records.all()
        for record in records:
            status_key = f"status_{record.id}"
            remarks_key = f"remarks_{record.id}"

            if status_key in request.form:
                new_status = request.form[status_key]
                if new_status in [s.value for s in AttendanceStatus]:
                    if record.status != new_status:
                        if new_status == AttendanceStatus.PRESENT.value:
                            if record.check_type != 'self_checked':
                                record.check_type = 'teacher_checked'
                                record.checkin_timestamp = datetime.now()
                                record.remarks = "Signed by teacher"
                        elif new_status == AttendanceStatus.ABSENT.value:
                            record.check_type = 'none'
                            record.checkin_timestamp = None
                            record.remarks = "Marked absent by teacher"
                    record.status = new_status

            if remarks_key in request.form and request.form[remarks_key].strip():
                record.remarks = request.form[remarks_key].strip()

            record.marked_by_user_id = current_user.id
            record.updated_at = datetime.now(timezone.utc)

        db.session.commit()
        log_action('UPDATE_SESSION_REGISTER', target_type='AttendanceSession', target_id=session.id,
                   details=f"Teacher updated attendance records for session '{session.title}'.")
        flash("Attendance register saved successfully.", 'success')
        return redirect(url_for('teacher.session_take', session_id=session.id))

    records = (
        session.records
        .outerjoin(StudentProfile, StudentProfile.id == AttendanceRecord.student_id)
        .outerjoin(User, User.id == StudentProfile.user_id)
        .order_by(db.func.coalesce(User.last_name, AttendanceRecord.archived_student_name, '').asc())
        .all()
    )

    return render_template('teacher/session_take.html',
                           session=session,
                           records=records,
                           statuses=AttendanceStatus)


@teacher_bp.route('/courses/<int:course_id>')
def course_detail(course_id):
    course = db.get_or_404(Course, course_id)
    verify_teacher_course_access(course)

    overview = calculate_course_overview(course_id)
    sess_query = AttendanceSession.query.filter_by(course_id=course_id)
    if not current_user.is_admin and course.teacher_id != current_user.id:
        sess_query = sess_query.filter_by(teacher_id=current_user.id)
    sessions = sess_query.order_by(AttendanceSession.session_date.desc()).all()

    return render_template('teacher/course_detail.html',
                           course=course,
                           overview=overview,
                           sessions=sessions)


@teacher_bp.route('/records/<int:record_id>/edit', methods=['GET', 'POST'])
def record_edit(record_id):
    record = db.get_or_404(AttendanceRecord, record_id)
    verify_teacher_session_access(record.session)

    form = AttendanceRecordEditForm(obj=record)
    if form.validate_on_submit():
        old_status = record.status
        record.status = form.status.data
        record.remarks = form.remarks.data.strip()
        record.marked_by_user_id = current_user.id
        record.updated_at = datetime.now(timezone.utc)

        db.session.commit()
        log_action('EDIT_ATTENDANCE_RECORD', target_type='AttendanceRecord', target_id=record.id,
                   details=f"Status changed from {old_status} to {record.status} for student {record.display_student_name}.")
        flash("Record updated successfully.", 'success')
        return redirect(url_for('teacher.session_take', session_id=record.session_id))

    return render_template('teacher/record_edit.html', form=form, record=record)


@teacher_bp.route('/corrections')
def corrections_list():
    from app.models.academic import TeacherGroupAssignment
    if current_user.is_admin:
        courses = Course.query.all()
    else:
        assigned_names = [a.course for a in TeacherGroupAssignment.query.filter_by(teacher_id=current_user.id).all()]
        courses = Course.query.filter(
            db.or_(
                Course.teacher_id == current_user.id,
                Course.name.in_(assigned_names) if assigned_names else db.false()
            )
        ).all()
    course_ids = [c.id for c in courses]

    requests = db.session.query(CorrectionRequest).join(AttendanceRecord).join(AttendanceSession).filter(
        AttendanceSession.course_id.in_(course_ids)
    ).order_by(CorrectionRequest.created_at.desc()).all() if course_ids else []
    requests = [r for r in requests if teacher_can_access_session(current_user, r.record.session)]

    return render_template('teacher/corrections_list.html', requests=requests)


@teacher_bp.route('/corrections/<int:req_id>/review', methods=['GET', 'POST'])
def correction_review(req_id):
    req = db.get_or_404(CorrectionRequest, req_id)
    verify_teacher_session_access(req.record.session)

    form = CorrectionReviewForm()
    if form.validate_on_submit():
        decision = form.decision.data
        req.status = decision
        req.review_comment = form.review_comment.data.strip() if form.review_comment.data else None
        req.reviewed_by_id = current_user.id
        req.reviewed_at = datetime.now(timezone.utc)

        if decision == CorrectionStatus.APPROVED.value:
            req.record.status = req.requested_status
            req.record.remarks = f"Approved correction: {req.reason}"
            req.record.marked_by_user_id = current_user.id
            req.record.updated_at = datetime.now(timezone.utc)

        db.session.commit()
        log_action('REVIEW_CORRECTION', target_type='CorrectionRequest', target_id=req.id,
                   details=f"Decision: {decision} on request #{req.id}.")
        flash(f"Correction request marked as {decision}.", 'success')
        return redirect(url_for('teacher.corrections_list'))

    return render_template('teacher/correction_review.html', req=req, form=form)
