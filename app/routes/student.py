from datetime import datetime, timezone, time as dt_time
from flask import Blueprint, render_template, redirect, url_for, flash, abort, request, current_app
from flask_login import login_required, current_user
from app.ext import db, limiter
from app.models.academic import Course, Enrollment, StudentProfile, TeacherGroupAssignment
from app.models.attendance import AttendanceRecord, AttendanceSession, AttendanceStatus, CorrectionRequest, CorrectionStatus, SessionStatus
from app.forms.attendance_forms import CorrectionRequestForm, PinCheckinForm
from app.routes.auth_decorators import student_required
from app.services.attendance_service import (
    calculate_student_course_attendance,
    calculate_student_overall_attendance,
    get_eligible_active_sessions_for_student,
    is_student_eligible_for_session,
    mark_late_if_applicable,
)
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

    # Find active sessions strictly matching the student's course, year, and group
    active_sessions_query = get_eligible_active_sessions_for_student(profile)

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

    # Build Subject -> Topic -> Attendance Session hierarchy from real DB records
    def _session_subject(sess):
        if sess.subject and sess.subject.strip():
            return sess.subject.strip()
        return sess.course.name if sess.course else 'General'

    subjects_map = {}

    def _ensure_subject(subj_name, course_name=None):
        if subj_name not in subjects_map:
            subjects_map[subj_name] = {
                'name': subj_name,
                'course_name': course_name or profile.course or '',
                'topics_map': {},
                'active_count': 0,
                'records': [],
            }
        return subjects_map[subj_name]

    # 1. Include subjects from authorized TeacherGroupAssignments for student's (course, year, group)
    if profile.course and profile.academic_year and profile.group_name:
        group_assignments = TeacherGroupAssignment.query.filter_by(
            course=profile.course,
            academic_year=profile.academic_year,
            group_name=profile.group_name,
        ).all()
        for ga in group_assignments:
            if ga.subject and ga.subject.strip():
                _ensure_subject(ga.subject.strip(), ga.course)

    # 2. Populate active sessions under Subject -> Topic
    for item in active_sessions_data:
        sess = item['session']
        subj_name = _session_subject(sess)
        subj_entry = _ensure_subject(subj_name, sess.course.name if sess.course else None)
        subj_entry['active_count'] += 1
        topic_title = sess.title or 'General Session'
        topic_entry = subj_entry['topics_map'].setdefault(topic_title, {
            'title': topic_title,
            'active_sessions': [],
            'history_count': 0,
        })
        topic_entry['active_sessions'].append(item)

    # 3. Populate history records under Subject -> Topic and compute per-subject stats
    for r in history_records:
        sess = r.session
        subj_name = _session_subject(sess)
        subj_entry = _ensure_subject(subj_name, sess.course.name if sess.course else None)
        subj_entry['records'].append(r)
        topic_title = sess.title or 'General Session'
        topic_entry = subj_entry['topics_map'].setdefault(topic_title, {
            'title': topic_title,
            'active_sessions': [],
            'history_count': 0,
        })
        topic_entry['history_count'] += 1

    subjects_list = []
    for subj_name in sorted(subjects_map.keys()):
        entry = subjects_map[subj_name]
        recs = entry['records']
        total = len(recs)
        present = sum(1 for r in recs if r.status == AttendanceStatus.PRESENT.value)
        late = sum(1 for r in recs if r.status == AttendanceStatus.LATE.value)
        excused = sum(1 for r in recs if r.status == AttendanceStatus.EXCUSED.value)
        attended = present + late
        eligible = total - excused
        pct = round((attended / eligible * 100.0), 1) if eligible > 0 else 100.0

        topics = list(entry['topics_map'].values())
        subjects_list.append({
            'name': entry['name'],
            'course_name': entry['course_name'],
            'active_count': entry['active_count'],
            'topics': topics,
            'topics_count': len(topics),
            'total_records': total,
            'percentage': pct,
        })

    selected_subject = request.args.get('subject', '').strip()
    if selected_subject and selected_subject not in subjects_map:
        selected_subject = ''

    selected_status = request.args.get('status', 'all').strip().lower()
    valid_statuses = {s.value for s in AttendanceStatus}
    if selected_status not in valid_statuses:
        selected_status = 'all'

    filtered_subjects = [s for s in subjects_list if not selected_subject or s['name'] == selected_subject]
    filtered_history = [
        r for r in history_records
        if (not selected_subject or _session_subject(r.session) == selected_subject)
        and (selected_status == 'all' or r.status == selected_status)
    ]

    page = request.args.get('page', 1, type=int)
    per_page = current_app.config.get('ITEMS_PER_PAGE', 15)
    total_filtered = len(filtered_history)
    total_pages = max(1, (total_filtered + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    paginated_history = filtered_history[(page - 1) * per_page : page * per_page]

    return render_template('student/dashboard.html',
                           profile=profile,
                           active_sessions=active_sessions_data,
                           history_records=paginated_history,
                           total_history_count=total_filtered,
                           history_page=page,
                           history_total_pages=total_pages,
                           all_history_count=len(history_records),
                           overall_stats=overall_stats,
                           subjects=subjects_list,
                           filtered_subjects=filtered_subjects,
                           selected_subject=selected_subject,
                           selected_status=selected_status)


@student_bp.route('/sessions/<int:session_id>/mark', methods=['POST'])
def mark_presence(session_id):
    """Student marks presence: Present (Self-Checked) or Not Present."""
    profile = current_user.student_profile
    session = db.get_or_404(AttendanceSession, session_id)

    # Strict server-side eligibility enforcement (course + year + group)
    if not is_student_eligible_for_session(profile, session):
        flash("You are not eligible for this attendance session.", "danger")
        return redirect(url_for('student.dashboard'))

    # Time-window enforcement: student can only check in during the session window
    now = datetime.now()
    session_start = datetime.combine(session.session_date, session.start_time)
    session_end = datetime.combine(session.session_date, session.end_time)
    if now < session_start:
        flash(f"Check-in is not open yet. Session starts at {session_start.strftime('%H:%M')} on {session.session_date.strftime('%Y-%m-%d')}.", "warning")
        return redirect(url_for('student.dashboard'))
    if now > session_end:
        flash(f"Check-in window has closed. Session ended at {session_end.strftime('%H:%M')} on {session.session_date.strftime('%Y-%m-%d')}.", "warning")
        return redirect(url_for('student.dashboard'))
    if not session.is_active:
        flash("This session is no longer open for student check-ins.", "warning")
        return redirect(url_for('student.dashboard'))

    existing_record = AttendanceRecord.query.filter_by(session_id=session.id, student_id=profile.id).first()
    if existing_record and existing_record.status in (AttendanceStatus.PRESENT.value, AttendanceStatus.LATE.value):
        flash("You have already checked in for this session.", "info")
        return redirect(url_for('student.dashboard'))

    choice = request.form.get('choice', 'present')

    record = AttendanceRecord.query.filter_by(session_id=session.id, student_id=profile.id).first()
    if not record:
        record = AttendanceRecord(
            session_id=session.id,
            student_id=profile.id,
            marked_by_user_id=current_user.id
        )
        db.session.add(record)

    if choice == 'present':
        record.status = AttendanceStatus.PRESENT.value
        record.check_type = 'self_checked'
        record.checkin_timestamp = now
        record.arrival_time = now.time()
        record.marked_by_user_id = current_user.id
        record.remarks = f"Self-checked at {now.strftime('%H:%M:%S')}"
        # Auto-detect late arrival based on session late threshold
        mark_late_if_applicable(record, session)
        flash(f"You have been marked PRESENT (Self-Checked at {now.strftime('%H:%M:%S')}).", "success")
    else:
        record.status = AttendanceStatus.ABSENT.value
        record.check_type = 'none'
        record.checkin_timestamp = None
        record.marked_by_user_id = current_user.id
        record.remarks = "Student indicated Not Present"
        flash("You marked yourself NOT PRESENT.", "info")

    db.session.commit()
    log_action('STUDENT_PRESENCE_TOGGLE', target_type='AttendanceRecord', target_id=record.id,
               details=f"Student {current_user.username} set status to {record.status} ({record.check_label}).")
    return redirect(url_for('student.dashboard'))


@student_bp.route('/sessions/<int:session_id>/pin-checkin', methods=['GET', 'POST'])
@limiter.limit(lambda: current_app.config.get('RATELIMIT_PIN_CHECKIN', '10 per minute'), methods=['POST'])
def pin_checkin(session_id):
    """Student checks in using a 4-digit PIN displayed by the teacher."""
    profile = current_user.student_profile
    session = db.get_or_404(AttendanceSession, session_id)

    # Strict server-side eligibility enforcement (course + year + group)
    if not is_student_eligible_for_session(profile, session):
        flash("You are not eligible for this attendance session.", "danger")
        return redirect(url_for('student.dashboard'))

    # Time-window enforcement
    now = datetime.now()
    session_start = datetime.combine(session.session_date, session.start_time)
    session_end = datetime.combine(session.session_date, session.end_time)
    if now < session_start:
        flash(f"Check-in is not open yet. Session starts at {session_start.strftime('%H:%M')} on {session.session_date.strftime('%Y-%m-%d')}.", "warning")
        return redirect(url_for('student.dashboard'))
    if now > session_end:
        flash(f"Check-in window has closed. Session ended at {session_end.strftime('%H:%M')} on {session.session_date.strftime('%Y-%m-%d')}.", "warning")
        return redirect(url_for('student.dashboard'))
    if not session.is_active:
        flash("This session is no longer open for student check-ins.", "warning")
        return redirect(url_for('student.dashboard'))

    existing_record = AttendanceRecord.query.filter_by(session_id=session.id, student_id=profile.id).first()
    if existing_record and existing_record.status in (AttendanceStatus.PRESENT.value, AttendanceStatus.LATE.value):
        flash("You have already checked in for this session.", "info")
        return redirect(url_for('student.dashboard'))

    form = PinCheckinForm()
    if form.validate_on_submit():
        pin = form.pin_code.data.strip()
        if not session.checkin_code or pin != session.checkin_code:
            flash("Invalid check-in PIN. Please try again.", "danger")
            return render_template('student/pin_checkin.html', form=form, session=session)

        # PIN valid - mark present
        now = datetime.now()
        record = AttendanceRecord.query.filter_by(session_id=session.id, student_id=profile.id).first()
        if not record:
            record = AttendanceRecord(
                session_id=session.id,
                student_id=profile.id,
                marked_by_user_id=current_user.id
            )
            db.session.add(record)

        record.status = AttendanceStatus.PRESENT.value
        record.check_type = 'self_checked'
        record.checkin_timestamp = now
        record.arrival_time = now.time()
        record.marked_by_user_id = current_user.id
        record.remarks = f"PIN check-in at {now.strftime('%H:%M:%S')}"
        mark_late_if_applicable(record, session)

        db.session.commit()
        log_action('STUDENT_PIN_CHECKIN', target_type='AttendanceRecord', target_id=record.id,
                   details=f"Student {current_user.username} checked in via PIN for session '{session.title}'.")
        flash(f"You checked in via PIN at {now.strftime('%H:%M:%S')} and are marked PRESENT.", "success")
        return redirect(url_for('student.dashboard'))

    return render_template('student/pin_checkin.html', form=form, session=session)


@student_bp.route('/sessions/<int:session_id>/checkin', methods=['POST'])
def checkin(session_id):
    """Backward compatibility alias for mark_presence."""
    return mark_presence(session_id)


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

    existing_rejected = CorrectionRequest.query.filter_by(
        record_id=record.id,
        student_id=profile.id,
        status=CorrectionStatus.REJECTED.value
    ).first()

    if existing_rejected:
        flash("Your attendance dispute for this record was rejected and is permanently closed.", "danger")
        return redirect(url_for('student.corrections_list'))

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
