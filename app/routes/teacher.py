import random
from datetime import datetime, timezone, date, time
from flask import Blueprint, render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user
from app.ext import db
from app.models.academic import Course, StudentProfile, Enrollment
from app.models.attendance import AttendanceSession, AttendanceRecord, CorrectionRequest, AttendanceStatus, SessionStatus, CorrectionStatus
from app.forms.attendance_forms import AttendanceSessionForm, AttendanceRecordEditForm, CorrectionReviewForm
from app.routes.auth_decorators import teacher_required
from app.services.attendance_service import populate_session_records, calculate_course_overview
from app.services.audit_service import log_action

teacher_bp = Blueprint('teacher', __name__, url_prefix='/teacher')


@teacher_bp.before_request
@login_required
@teacher_required
def require_teacher():
    pass


def verify_teacher_course_access(course: Course):
    """Teachers cannot access courses not assigned to them (unless Admin)."""
    if not current_user.is_admin and course.teacher_id != current_user.id:
        abort(403)


@teacher_bp.route('/dashboard')
def dashboard():
    courses = Course.query.filter_by(teacher_id=current_user.id, is_active=True).all() if not current_user.is_admin else Course.query.filter_by(is_active=True).all()
    course_ids = [c.id for c in courses]

    # Active / currently open sessions posted by this teacher
    active_sessions = AttendanceSession.query.filter(
        AttendanceSession.course_id.in_(course_ids),
        AttendanceSession.is_active == True
    ).order_by(AttendanceSession.created_at.desc()).all() if course_ids else []

    recent_sessions = AttendanceSession.query.filter(
        AttendanceSession.course_id.in_(course_ids)
    ).order_by(AttendanceSession.session_date.desc(), AttendanceSession.created_at.desc()).limit(10).all() if course_ids else []

    return render_template('teacher/dashboard.html',
                           courses=courses,
                           active_sessions=active_sessions,
                           recent_sessions=recent_sessions)


@teacher_bp.route('/courses/<int:course_id>/sessions/new', methods=['GET', 'POST'])
def session_create(course_id):
    course = db.get_or_404(Course, course_id)
    verify_teacher_course_access(course)

    if request.method == 'POST':
        title = request.form.get('title', '').strip() or f"Class Session - {date.today().strftime('%Y-%m-%d')}"
        room = request.form.get('room', '').strip() or 'Room 204'
        require_pin = request.form.get('require_pin') == '1'
        pin_code = str(random.randint(1000, 9999)) if require_pin else None

        now = datetime.now()
        session = AttendanceSession(
            course_id=course.id,
            teacher_id=current_user.id,
            title=title,
            session_date=date.today(),
            start_time=now.time(),
            end_time=time(23, 59),
            room=room,
            is_active=True,
            checkin_code=pin_code,
            status=SessionStatus.COMPLETED.value
        )
        db.session.add(session)
        db.session.commit()

        # Load enrolled students into session register as absent initially
        count = populate_session_records(session, default_status=AttendanceStatus.ABSENT.value)

        log_action('POST_ATTENDANCE_SESSION', target_type='AttendanceSession', target_id=session.id,
                   details=f"Teacher {current_user.username} posted attendance session '{session.title}' for {course.code}.")

        flash(f"Attendance session posted! {count} students loaded. Students can now sign in and mark present.", 'success')
        return redirect(url_for('teacher.session_take', session_id=session.id))

    return render_template('teacher/session_post.html', course=course, today=date.today())


@teacher_bp.route('/sessions/<int:session_id>/toggle-active', methods=['POST'])
def session_toggle_active(session_id):
    session = db.get_or_404(AttendanceSession, session_id)
    verify_teacher_course_access(session.course)

    session.is_active = not session.is_active
    db.session.commit()
    msg = "Session is now OPEN for student check-ins." if session.is_active else "Session is now CLOSED. No further student self-check-ins accepted."
    flash(msg, 'info')
    return redirect(url_for('teacher.session_take', session_id=session.id))


@teacher_bp.route('/sessions/<int:session_id>/take', methods=['GET', 'POST'])
def session_take(session_id):
    session = db.get_or_404(AttendanceSession, session_id)
    verify_teacher_course_access(session.course)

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
                    if record.status != new_status and new_status == AttendanceStatus.PRESENT.value and not record.checkin_timestamp:
                        record.checkin_timestamp = datetime.now()
                    record.status = new_status

            if remarks_key in request.form:
                record.remarks = request.form[remarks_key].strip()

            record.marked_by_user_id = current_user.id
            record.updated_at = datetime.now(timezone.utc)

        db.session.commit()
        log_action('UPDATE_SESSION_REGISTER', target_type='AttendanceSession', target_id=session.id,
                   details=f"Teacher updated attendance records for session '{session.title}'.")
        flash("Attendance register saved successfully.", 'success')
        return redirect(url_for('teacher.session_take', session_id=session.id))

    records = session.records.join(StudentProfile).join(StudentProfile.user).order_by(StudentProfile.user.property.mapper.class_.last_name.asc()).all()

    return render_template('teacher/session_take.html',
                           session=session,
                           records=records,
                           statuses=AttendanceStatus)


@teacher_bp.route('/courses/<int:course_id>')
def course_detail(course_id):
    course = db.get_or_404(Course, course_id)
    verify_teacher_course_access(course)

    overview = calculate_course_overview(course_id)
    sessions = AttendanceSession.query.filter_by(course_id=course_id).order_by(AttendanceSession.session_date.desc()).all()

    return render_template('teacher/course_detail.html',
                           course=course,
                           overview=overview,
                           sessions=sessions)


@teacher_bp.route('/records/<int:record_id>/edit', methods=['GET', 'POST'])
def record_edit(record_id):
    record = db.get_or_404(AttendanceRecord, record_id)
    verify_teacher_course_access(record.session.course)

    form = AttendanceRecordEditForm(obj=record)
    if form.validate_on_submit():
        old_status = record.status
        record.status = form.status.data
        record.remarks = form.remarks.data.strip()
        record.marked_by_user_id = current_user.id
        record.updated_at = datetime.now(timezone.utc)

        db.session.commit()
        log_action('EDIT_ATTENDANCE_RECORD', target_type='AttendanceRecord', target_id=record.id,
                   details=f"Status changed from {old_status} to {record.status} for student {record.student_profile.user.full_name}.")
        flash("Record updated successfully.", 'success')
        return redirect(url_for('teacher.session_take', session_id=record.session_id))

    return render_template('teacher/record_edit.html', form=form, record=record)


@teacher_bp.route('/corrections')
def corrections_list():
    courses = Course.query.filter_by(teacher_id=current_user.id).all() if not current_user.is_admin else Course.query.all()
    course_ids = [c.id for c in courses]

    requests = db.session.query(CorrectionRequest).join(AttendanceRecord).join(AttendanceSession).filter(
        AttendanceSession.course_id.in_(course_ids)
    ).order_by(CorrectionRequest.created_at.desc()).all() if course_ids else []

    return render_template('teacher/corrections_list.html', requests=requests)


@teacher_bp.route('/corrections/<int:req_id>/review', methods=['GET', 'POST'])
def correction_review(req_id):
    req = db.get_or_404(CorrectionRequest, req_id)
    verify_teacher_course_access(req.record.session.course)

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
