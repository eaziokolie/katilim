from datetime import datetime, timezone, time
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
    """Enforce authorization: Teachers cannot access courses not assigned to them (unless Admin)."""
    if not current_user.is_admin and course.teacher_id != current_user.id:
        abort(403)


@teacher_bp.route('/dashboard')
def dashboard():
    courses = Course.query.filter_by(teacher_id=current_user.id, is_active=True).all() if not current_user.is_admin else Course.query.filter_by(is_active=True).all()
    course_ids = [c.id for c in courses]

    recent_sessions = AttendanceSession.query.filter(
        AttendanceSession.course_id.in_(course_ids)
    ).order_by(AttendanceSession.session_date.desc()).limit(6).all() if course_ids else []

    pending_corrections = db.session.query(CorrectionRequest).join(AttendanceRecord).join(AttendanceSession).filter(
        AttendanceSession.course_id.in_(course_ids),
        CorrectionRequest.status == CorrectionStatus.PENDING.value
    ).count() if course_ids else 0

    return render_template('teacher/dashboard.html',
                           courses=courses,
                           recent_sessions=recent_sessions,
                           pending_corrections=pending_corrections)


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


@teacher_bp.route('/courses/<int:course_id>/sessions/new', methods=['GET', 'POST'])
def session_create(course_id):
    course = db.get_or_404(Course, course_id)
    verify_teacher_course_access(course)

    form = AttendanceSessionForm()
    if form.validate_on_submit():
        session = AttendanceSession(
            course_id=course.id,
            teacher_id=current_user.id,
            title=form.title.data.strip(),
            session_date=form.session_date.data,
            start_time=form.start_time.data,
            end_time=form.end_time.data,
            room=form.room.data.strip() if form.room.data else 'Lab 204',
            late_threshold_minutes=form.late_threshold_minutes.data,
            status=SessionStatus.COMPLETED.value
        )
        db.session.add(session)
        db.session.commit()

        # Automatically populate enrolled students with default Absent status
        count = populate_session_records(session, default_status=AttendanceStatus.ABSENT.value)

        log_action('CREATE_ATTENDANCE_SESSION', target_type='AttendanceSession', target_id=session.id,
                   details=f"Created session '{session.title}' for course {course.code} with {count} student records.")

        flash(f"Session created successfully with {count} enrolled students loaded.", 'success')
        return redirect(url_for('teacher.session_take', session_id=session.id))

    return render_template('teacher/session_form.html', form=form, course=course)


@teacher_bp.route('/sessions/<int:session_id>/take', methods=['GET', 'POST'])
def session_take(session_id):
    session = db.get_or_404(AttendanceSession, session_id)
    verify_teacher_course_access(session.course)

    # Ensure all enrolled students are in the session (if students were enrolled after session creation)
    populate_session_records(session, default_status=AttendanceStatus.ABSENT.value)

    if request.method == 'POST':
        # Batch save attendance records
        records = session.records.all()
        for record in records:
            status_key = f"status_{record.id}"
            remarks_key = f"remarks_{record.id}"

            if status_key in request.form:
                new_status = request.form[status_key]
                if new_status in [s.value for s in AttendanceStatus]:
                    record.status = new_status

            if remarks_key in request.form:
                record.remarks = request.form[remarks_key].strip()

            record.marked_by_user_id = current_user.id
            record.updated_at = datetime.now(timezone.utc)

        db.session.commit()
        log_action('MARK_ATTENDANCE_BATCH', target_type='AttendanceSession', target_id=session.id,
                   details=f"Updated attendance for {len(records)} students in session '{session.title}'.")
        flash("Attendance records saved successfully.", 'success')
        return redirect(url_for('teacher.session_take', session_id=session.id))

    records = session.records.join(StudentProfile).join(StudentProfile.user).order_by(StudentProfile.user.property.mapper.class_.last_name.asc()).all()

    return render_template('teacher/session_take.html',
                           session=session,
                           records=records,
                           statuses=AttendanceStatus)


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
                   details=f"Status changed from {old_status} to {record.status} for student {record.student_profile.user.full_name}. Reason: {record.remarks}")
        flash("Attendance record updated with audit justification.", 'success')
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
            # Apply requested change to the attendance record
            req.record.status = req.requested_status
            req.record.remarks = f"Corrected via approved request #{req.id}: {req.reason}"
            req.record.marked_by_user_id = current_user.id
            req.record.updated_at = datetime.now(timezone.utc)

        db.session.commit()
        log_action('REVIEW_CORRECTION', target_type='CorrectionRequest', target_id=req.id,
                   details=f"Decision: {decision} for correction request #{req.id} by teacher {current_user.username}.")
        flash(f"Correction request marked as {decision}.", 'success')
        return redirect(url_for('teacher.corrections_list'))

    return render_template('teacher/correction_review.html', req=req, form=form)
