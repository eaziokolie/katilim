import csv
import io
from flask import Blueprint, render_template, Response, abort, request
from flask_login import login_required, current_user
from app.ext import db
from app.models.academic import Course, StudentProfile
from app.models.attendance import AttendanceRecord, AttendanceSession, AttendanceStatus
from app.services.attendance_service import calculate_course_overview, calculate_student_course_attendance
from app.services.audit_service import log_action

reports_bp = Blueprint('reports', __name__, url_prefix='/reports')


@reports_bp.before_request
@login_required
def check_report_access():
    pass


@reports_bp.route('/course/<int:course_id>')
def course_report(course_id):
    course = db.get_or_404(Course, course_id)
    if not current_user.is_admin and course.teacher_id != current_user.id:
        abort(403)

    overview = calculate_course_overview(course_id)
    return render_template('reports/course_report.html', course=course, overview=overview)


@reports_bp.route('/course/<int:course_id>/export-csv')
def course_export_csv(course_id):
    course = db.get_or_404(Course, course_id)
    if not current_user.is_admin and course.teacher_id != current_user.id:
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


@reports_bp.route('/student/<int:student_id>/course/<int:course_id>')
def student_course_report(student_id, course_id):
    student = db.get_or_404(StudentProfile, student_id)
    course = db.get_or_404(Course, course_id)

    # Authorization
    if current_user.is_student:
        if current_user.student_profile.id != student.id:
            abort(403)
    elif current_user.is_teacher and not current_user.is_admin:
        if course.teacher_id != current_user.id:
            abort(403)

    stats = calculate_student_course_attendance(student.id, course.id)
    records = db.session.query(AttendanceRecord).join(AttendanceSession).filter(
        AttendanceRecord.student_id == student.id,
        AttendanceSession.course_id == course.id
    ).order_by(AttendanceSession.session_date.asc()).all()

    return render_template('reports/student_report.html', student=student, course=course, stats=stats, records=records)
