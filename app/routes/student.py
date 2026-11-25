from flask import Blueprint, render_template, redirect, url_for, flash, abort, request
from flask_login import login_required, current_user
from app.ext import db
from app.models.academic import Course, Enrollment, StudentProfile
from app.models.attendance import AttendanceRecord, AttendanceSession, CorrectionRequest, CorrectionStatus, SessionStatus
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
    courses_stats = []

    for enr in enrollments:
        stats = calculate_student_course_attendance(profile.id, enr.course_id)
        courses_stats.append({
            'course': enr.course,
            'stats': stats
        })

    overall_stats = calculate_student_overall_attendance(profile.id)
    pending_corrections = CorrectionRequest.query.filter_by(
        student_id=profile.id,
        status=CorrectionStatus.PENDING.value
    ).count()

    return render_template('student/dashboard.html',
                           profile=profile,
                           courses_stats=courses_stats,
                           overall_stats=overall_stats,
                           pending_corrections=pending_corrections)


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

    # Check if a pending correction request already exists for this record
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
