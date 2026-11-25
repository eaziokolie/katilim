from typing import Dict, List, Any
from app.ext import db
from app.models.academic import Course, Enrollment, StudentProfile
from app.models.attendance import AttendanceSession, AttendanceRecord, AttendanceStatus, SessionStatus


def populate_session_records(session: AttendanceSession, default_status: str = AttendanceStatus.ABSENT.value) -> int:
    """
    Automatically populates attendance records for all active enrolled students in the course.
    Prevents duplicates if records already exist.
    """
    enrollments = Enrollment.query.filter_by(course_id=session.course_id, is_active=True).all()
    created_count = 0

    for enrollment in enrollments:
        existing = AttendanceRecord.query.filter_by(
            session_id=session.id,
            student_id=enrollment.student_id
        ).first()

        if not existing:
            record = AttendanceRecord(
                session_id=session.id,
                student_id=enrollment.student_id,
                status=default_status,
                marked_by_user_id=session.teacher_id
            )
            db.session.add(record)
            created_count += 1

    if created_count > 0:
        db.session.commit()
    return created_count


def calculate_student_course_attendance(student_profile_id: int, course_id: int) -> Dict[str, Any]:
    """
    Calculate attendance statistics for a single student in a specific course.
    
    Academic Policy (WSB Merito Standard):
    - Attended = Present + Late
    - Excused = Legitimate documented absence; excluded from the eligible denominator.
    - Eligible Sessions = Total Sessions - Excused Sessions
    - Rate (%) = (Attended / Eligible Sessions) * 100
    - If Eligible Sessions == 0, Rate is 100.0% (no non-excused missed sessions).
    """
    records = db.session.query(AttendanceRecord).join(AttendanceSession).filter(
        AttendanceRecord.student_id == student_profile_id,
        AttendanceSession.course_id == course_id,
        AttendanceSession.status != SessionStatus.CANCELLED.value
    ).all()

    total = len(records)
    present = sum(1 for r in records if r.status == AttendanceStatus.PRESENT.value)
    late = sum(1 for r in records if r.status == AttendanceStatus.LATE.value)
    absent = sum(1 for r in records if r.status == AttendanceStatus.ABSENT.value)
    excused = sum(1 for r in records if r.status == AttendanceStatus.EXCUSED.value)

    attended = present + late
    eligible = total - excused
    rate = round((attended / eligible * 100.0), 1) if eligible > 0 else 100.0

    return {
        'total_sessions': total,
        'present': present,
        'late': late,
        'absent': absent,
        'excused': excused,
        'attended': attended,
        'eligible': eligible,
        'percentage': rate,
        'is_at_risk': rate < 75.0 and total >= 3
    }


def calculate_student_overall_attendance(student_profile_id: int) -> Dict[str, Any]:
    """Calculate cumulative attendance statistics across all enrolled courses for a student."""
    records = db.session.query(AttendanceRecord).join(AttendanceSession).filter(
        AttendanceRecord.student_id == student_profile_id,
        AttendanceSession.status != SessionStatus.CANCELLED.value
    ).all()

    total = len(records)
    present = sum(1 for r in records if r.status == AttendanceStatus.PRESENT.value)
    late = sum(1 for r in records if r.status == AttendanceStatus.LATE.value)
    absent = sum(1 for r in records if r.status == AttendanceStatus.ABSENT.value)
    excused = sum(1 for r in records if r.status == AttendanceStatus.EXCUSED.value)

    attended = present + late
    eligible = total - excused
    rate = round((attended / eligible * 100.0), 1) if eligible > 0 else 100.0

    return {
        'total_sessions': total,
        'present': present,
        'late': late,
        'absent': absent,
        'excused': excused,
        'attended': attended,
        'eligible': eligible,
        'percentage': rate,
        'is_at_risk': rate < 75.0 and total >= 3
    }


def calculate_course_overview(course_id: int) -> Dict[str, Any]:
    """Calculate overall course attendance statistics, sessions count, and student roster summary."""
    course = db.session.get(Course, course_id)
    if not course:
        return {}

    sessions = AttendanceSession.query.filter_by(
        course_id=course_id
    ).filter(AttendanceSession.status != SessionStatus.CANCELLED.value).all()

    session_ids = [s.id for s in sessions]
    records = AttendanceRecord.query.filter(AttendanceRecord.session_id.in_(session_ids)).all() if session_ids else []

    total_records = len(records)
    present = sum(1 for r in records if r.status == AttendanceStatus.PRESENT.value)
    late = sum(1 for r in records if r.status == AttendanceStatus.LATE.value)
    absent = sum(1 for r in records if r.status == AttendanceStatus.ABSENT.value)
    excused = sum(1 for r in records if r.status == AttendanceStatus.EXCUSED.value)

    attended = present + late
    eligible = total_records - excused
    rate = round((attended / eligible * 100.0), 1) if eligible > 0 else 100.0

    enrollments = Enrollment.query.filter_by(course_id=course_id, is_active=True).all()

    # Per student stats
    roster_stats = []
    at_risk_students = []
    for enr in enrollments:
        stats = calculate_student_course_attendance(enr.student_id, course_id)
        student = enr.student_profile
        entry = {
            'student_id': student.id,
            'full_name': student.user.full_name,
            'index_number': student.student_index_number,
            'group_name': student.group_name,
            'stats': stats
        }
        roster_stats.append(entry)
        if stats['is_at_risk']:
            at_risk_students.append(entry)

    return {
        'course': course,
        'total_sessions': len(sessions),
        'total_enrolled': len(enrollments),
        'overall_rate': rate,
        'breakdown': {
            'present': present,
            'late': late,
            'absent': absent,
            'excused': excused
        },
        'roster_stats': roster_stats,
        'at_risk_students': at_risk_students
    }
