import csv
import io
from flask import Blueprint, render_template, Response, abort, request
from flask_login import login_required, current_user
from app.ext import db
from app.models.academic import Course, StudentProfile, TeacherGroupAssignment
from app.models.attendance import AttendanceRecord, AttendanceSession, AttendanceStatus
from app.services.attendance_service import calculate_course_overview, calculate_student_course_attendance, teacher_can_access_course
from app.services.audit_service import log_action

reports_bp = Blueprint('reports', __name__, url_prefix='/reports')


@reports_bp.before_request
@login_required
def check_report_access():
    pass


@reports_bp.route('/course/<int:course_id>')
def course_report(course_id):
    course = db.get_or_404(Course, course_id)
    if not teacher_can_access_course(current_user, course):
        abort(403)

    overview = calculate_course_overview(course_id)
    all_roster = overview.get('roster_stats', [])

    # If a non-admin teacher has explicit group assignments for this course,
    # scope the roster strictly to the (academic_year, group_name) groups they manage.
    if not current_user.is_admin and current_user.is_teacher:
        teacher_assignments = TeacherGroupAssignment.query.filter_by(
            teacher_id=current_user.id,
            course=course.name
        ).all()
        if teacher_assignments:
            allowed_pairs = {(a.academic_year, a.group_name) for a in teacher_assignments}
            all_roster = [
                item for item in all_roster
                if (item.get('academic_year'), item.get('group_name')) in allowed_pairs
            ]

    search = request.args.get('search', '').strip()
    group_filter = request.args.get('group_name', '').strip()

    available_groups = sorted({
        item['group_name'] for item in all_roster if item.get('group_name')
    })

    filtered_roster = all_roster
    if group_filter:
        filtered_roster = [
            item for item in filtered_roster
            if (item.get('group_name') or '') == group_filter
        ]
    if search:
        q = search.lower()
        filtered_roster = [
            item for item in filtered_roster
            if q in (item.get('full_name') or '').lower()
            or q in (item.get('index_number') or '').lower()
        ]

    return render_template(
        'reports/course_report.html',
        course=course,
        overview=overview,
        total_roster_count=len(all_roster),
        filtered_roster=filtered_roster,
        available_groups=available_groups,
        search=search,
        group_filter=group_filter,
    )


@reports_bp.route('/course/<int:course_id>/export-csv')
def course_export_csv(course_id):
    course = db.get_or_404(Course, course_id)
    if not teacher_can_access_course(current_user, course):
        abort(403)

    overview = calculate_course_overview(course_id)
    output = io.StringIO()
    writer = csv.writer(output)

    # Header
    writer.writerow(['AttendEase - Course Attendance Report'])
    writer.writerow(['Course Code', course.code])
    writer.writerow(['Course Name', course.name])
    writer.writerow(['Teacher', course.teacher.full_name if course.teacher else 'Unassigned'])
    writer.writerow(['Total Sessions', overview.get('total_sessions', 0)])
    writer.writerow(['Overall Course Attendance Rate (%)', f"{overview.get('overall_rate', 0)}%"])
    writer.writerow([])

    # Table columns
    writer.writerow(['Index Number', 'Student Name', 'Group', 'Present', 'Late', 'Absent', 'Excused', 'Total Eligible', 'Attendance Rate (%)', 'Status'])

    for item in overview.get('roster_stats', []):
        st = item['stats']
        status_label = 'AT RISK' if st['is_at_risk'] else 'GOOD'
        writer.writerow([
            item['index_number'],
            item['full_name'],
            item['group_name'],
            st['present'],
            st['late'],
            st['absent'],
            st['excused'],
            st['eligible'],
            f"{st['percentage']}%",
            status_label
        ])

    log_action('EXPORT_COURSE_CSV', target_type='Course', target_id=course.id,
               details=f"Exported attendance CSV report for course {course.code}.")

    filename = f"attendease_{course.code}_report.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-disposition": f"attachment; filename={filename}"}
    )


@reports_bp.route('/student/<int:student_id>/course/<int:course_id>/export-csv')
def student_course_export_csv(student_id, course_id):
    student = db.get_or_404(StudentProfile, student_id)
    course = db.get_or_404(Course, course_id)

    # Authorization
    if current_user.is_student:
        if current_user.student_profile.id != student.id:
            abort(403)
    elif current_user.is_teacher and not current_user.is_admin:
        if not teacher_can_access_course(current_user, course):
            abort(403)

    stats = calculate_student_course_attendance(student.id, course.id)
    records = db.session.query(AttendanceRecord).join(AttendanceSession).filter(
        AttendanceRecord.student_id == student.id,
        AttendanceSession.course_id == course.id
    ).order_by(AttendanceSession.session_date.asc()).all()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow(['AttendEase - Student Attendance Report'])
    writer.writerow(['Student', student.user.full_name])
    writer.writerow(['Index Number', student.student_index_number])
    writer.writerow(['Group', student.group_name])
    writer.writerow(['Course Code', course.code])
    writer.writerow(['Course Name', course.name])
    writer.writerow(['Total Sessions', stats.get('total_sessions', 0)])
    writer.writerow(['Attendance Rate (%)', f"{stats.get('percentage', 0)}%"])
    writer.writerow(['Status', 'AT RISK' if stats.get('is_at_risk') else 'GOOD'])
    writer.writerow([])
    writer.writerow(['Date', 'Course', 'Topic', 'Status', 'Check-in Time', 'Remarks'])

    for r in records:
        writer.writerow([
            r.session.session_date.strftime('%Y-%m-%d'),
            r.session.course.code,
            r.session.title,
            r.status.title(),
            r.checkin_timestamp.strftime('%Y-%m-%d %H:%M:%S') if r.checkin_timestamp else '',
            r.remarks or ''
        ])

    log_action('EXPORT_STUDENT_CSV', target_type='StudentProfile', target_id=student.id,
               details=f"Exported attendance CSV for {student.user.full_name} in course {course.code}.")

    filename = f"attendease_student_{student.student_index_number}_{course.code}_report.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-disposition": f"attachment; filename={filename}"}
    )


@reports_bp.route('/student/<int:student_id>/course/<int:course_id>')
def student_course_report(student_id, course_id):
    student = db.get_or_404(StudentProfile, student_id)
    course = db.get_or_404(Course, course_id)

    # Authorization
    if current_user.is_student:
        if current_user.student_profile.id != student.id:
            abort(403)
    elif current_user.is_teacher and not current_user.is_admin:
        if not teacher_can_access_course(current_user, course):
            abort(403)

    stats = calculate_student_course_attendance(student.id, course.id)
    records = db.session.query(AttendanceRecord).join(AttendanceSession).filter(
        AttendanceRecord.student_id == student.id,
        AttendanceSession.course_id == course.id
    ).order_by(AttendanceSession.session_date.asc()).all()

    return render_template('reports/student_report.html', student=student, course=course, stats=stats, records=records)
