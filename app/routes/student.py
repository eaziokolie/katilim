from datetime import datetime, timezone
from flask import Blueprint, render_template, redirect, url_for, flash, abort, request
from flask_login import login_required, current_user
from app.ext import db
from app.models.academic import Course, Enrollment, StudentProfile
from app.models.attendance import AttendanceRecord, AttendanceSession, AttendanceStatus, CorrectionRequest, CorrectionStatus, SessionStatus
from app.forms.attendance_forms import CorrectionRequestForm
from app.routes.auth_decorators import student_required
from app.services.attendance_service import calculate_student_course_attendance, calculate_student_overall_attendance
from app.services.audit_service import log_action

student_bp = Blueprint('student', __name__, url_prefix='/student')


@student_bp.before_request
@login_required
@student_required
def require_student():
    pass


@student_bp.route('/dashboard')
def dashboard():
    profile = current_user.student_profile
    if not profile:
        flash("Student profile not found. Please contact administration.", "danger")
        return redirect(url_for('main.index'))

    enrollments = Enrollment.query.filter_by(student_id=profile.id, is_active=True).all()
    enrolled_course_ids = [e.course_id for e in enrollments]

    # Find active / posted sessions for the student's courses
    active_sessions_query = AttendanceSession.query.filter(
        AttendanceSession.course_id.in_(enrolled_course_ids),
        AttendanceSession.is_active == True
    ).order_by(AttendanceSession.created_at.desc()).all() if enrolled_course_ids else []

    active_sessions_data = []
    for s in active_sessions_query:
        record = AttendanceRecord.query.filter_by(session_id=s.id, student_id=profile.id).first()
        is_checked_in = record is not None and record.status == AttendanceStatus.PRESENT.value
        ts = record.checkin_timestamp or record.marked_at if record else None
        active_sessions_data.append({
            'session': s,
            'record': record,
            'is_checked_in': is_checked_in,
            'checkin_time': ts.strftime('%H:%M:%S') if ts else None
        })

    # Student's past attendance records with timestamps
    history_records = db.session.query(AttendanceRecord).join(AttendanceSession).filter(
        AttendanceRecord.student_id == profile.id
    ).order_by(AttendanceSession.session_date.desc(), AttendanceRecord.marked_at.desc()).all()

    overall_stats = calculate_student_overall_attendance(profile.id)

    return render_template('student/dashboard.html',
                           profile=profile,
                           active_sessions=active_sessions_data,
                           history_records=history_records,
                           overall_stats=overall_stats)


@student_bp.route('/sessions/<int:session_id>/checkin', methods=['POST'])
def checkin(session_id):
    """Simple one-click presence marking with automatic timestamp."""
    profile = current_user.student_profile
    session = db.get_or_404(AttendanceSession, session_id)

    # Check enrollment
    is_enrolled = Enrollment.query.filter_by(student_id=profile.id, course_id=session.course_id, is_active=True).first()
    if not is_enrolled:
        flash("You are not enrolled in this course.", "danger")
        return redirect(url_for('student.dashboard'))

    if not session.is_active:
        flash("This attendance session has already been closed by the instructor.", "warning")
        return redirect(url_for('student.dashboard'))

    # Verify optional checkin code if required by instructor
    entered_code = request.form.get('checkin_code', '').strip()
    if session.checkin_code and session.checkin_code != entered_code:
        flash(f"Invalid session check-in code. Please enter the 4-digit code provided by your instructor.", "danger")
        return redirect(url_for('student.dashboard'))

    now = datetime.now()
    record = AttendanceRecord.query.filter_by(session_id=session.id, student_id=profile.id).first()
    if not record:
        record = AttendanceRecord(
            session_id=session.id,
            student_id=profile.id,
            status=AttendanceStatus.PRESENT.value,
            checkin_timestamp=now,
            arrival_time=now.time(),
            marked_by_user_id=current_user.id,
            remarks=f"Self-marked present at {now.strftime('%H:%M:%S')}"
        )
        db.session.add(record)
    else:
        record.status = AttendanceStatus.PRESENT.value
        record.checkin_timestamp = now
        record.arrival_time = now.time()
        record.marked_by_user_id = current_user.id
        record.remarks = f"Self-marked present at {now.strftime('%H:%M:%S')}"

    db.session.commit()
    log_action('STUDENT_CHECKIN', target_type='AttendanceRecord', target_id=record.id,
               details=f"Student {current_user.username} marked present for '{session.title}' at {now.strftime('%Y-%m-%d %H:%M:%S')}.")

    flash(f"You have been marked PRESENT for '{session.course.code}: {session.title}'. Timestamp recorded: {now.strftime('%H:%M:%S')}.", "success")
    return redirect(url_for('student.dashboard'))


@student_bp.route('/courses/<int:course_id>')
def course_attendance(course_id):
    profile = current_user.student_profile
    enrollment = Enrollment.query.filter_by(student_id=profile.id, course_id=course_id).first_or_404()

    stats = calculate_student_course_attendance(profile.id, course_id)
    records = db.session.query(AttendanceRecord).join(AttendanceSession).filter(
        AttendanceRecord.student_id == profile.id,
        AttendanceSession.course_id == course_id,
        AttendanceSession.status != SessionStatus.CANCELLED.value
    ).order_by(AttendanceSession.session_date.desc()).all()

    return render_template('student/course_attendance.html',
                           course=enrollment.course,
                           stats=stats,
                           records=records)


@student_bp.route('/records/<int:record_id>/dispute', methods=['GET', 'POST'])
def record_dispute(record_id):
    profile = current_user.student_profile
    record = AttendanceRecord.query.filter_by(id=record_id, student_id=profile.id).first_or_404()

    existing_pending = CorrectionRequest.query.filter_by(
        record_id=record.id,
        student_id=profile.id,
        status=CorrectionStatus.PENDING.value
    ).first()

    if existing_pending:
        flash("You already have an active pending correction request for this session.", "warning")
        return redirect(url_for('student.corrections_list'))

    form = CorrectionRequestForm()
    if form.validate_on_submit():
        correction = CorrectionRequest(
            record_id=record.id,
            student_id=profile.id,
            requested_status=form.requested_status.data,
            reason=form.reason.data.strip(),
            status=CorrectionStatus.PENDING.value
        )
        db.session.add(correction)
        db.session.commit()

        log_action('SUBMIT_CORRECTION_REQUEST', target_type='CorrectionRequest', target_id=correction.id,
                   details=f"Student {current_user.username} submitted dispute for session '{record.session.title}'.")
        flash("Your correction request has been submitted to your teacher for review.", "success")
        return redirect(url_for('student.corrections_list'))

    return render_template('student/record_dispute.html', record=record, form=form)


@student_bp.route('/corrections')
def corrections_list():
    profile = current_user.student_profile
    requests = CorrectionRequest.query.filter_by(
        student_id=profile.id
    ).order_by(CorrectionRequest.created_at.desc()).all()

    return render_template('student/corrections_list.html', requests=requests)
