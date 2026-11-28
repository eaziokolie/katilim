from typing import Dict, List, Any
from datetime import datetime, time as dt_time, timezone
from app.ext import db
from app.models.academic import Course, Enrollment, StudentProfile, TeacherGroupAssignment
from app.models.attendance import AttendanceSession, AttendanceRecord, AttendanceStatus, SessionStatus
from app.services.academic_constants import STANDARD_COURSES


def teacher_can_access_course(user, course: Course) -> bool:
    """
    A teacher can access a course if they are an admin, the course's assigned teacher,
    or have a TeacherGroupAssignment for that course name.
    """
    if not user or not course:
        return False
    if user.is_admin:
        return True
    if not user.is_teacher:
        return False
    if course.teacher_id == user.id:
        return True
    return TeacherGroupAssignment.query.filter_by(
        teacher_id=user.id,
        course=course.name
    ).first() is not None


def teacher_can_access_session(user, session: AttendanceSession) -> bool:
    """
    A teacher can manage a session if they are an admin or the teacher who created the session.
    Multiple teachers sharing a course/group cannot manage each other's sessions.
    """
    if not user or not session:
        return False
    if user.is_admin:
        return True
    if not user.is_teacher:
        return False
    return session.teacher_id == user.id


def is_student_eligible_for_session(profile: StudentProfile, session: AttendanceSession) -> bool:
    """
    Determine whether a student is eligible for an attendance session.
    When a session specifies academic_year and group_name for a standard course,
    all three fields (course + academic_year + group_name) must match exactly.
    """
    if not profile or not session:
        return False

    if session.academic_year is not None and session.academic_year != profile.academic_year:
        return False
    if session.group_name and session.group_name != profile.group_name:
        return False

    course_name = session.course.name if session.course else None
    if course_name in STANDARD_COURSES:
        return profile.course == course_name

    # Custom catalog course (e.g. CS101): require active enrollment
    enrolled = Enrollment.query.filter_by(
        student_id=profile.id, course_id=session.course_id, is_active=True
    ).first()
    return enrolled is not None


def sync_student_course_enrollment(profile: StudentProfile) -> None:
    """
    Ensure the student has an active Enrollment for the Course matching profile.course
    (if such a Course exists), keeping reports and course attendance views in sync.
    """
    if not profile or not profile.course:
        return
    course = Course.query.filter_by(name=profile.course).first()
    if not course:
        return
    existing = Enrollment.query.filter_by(student_id=profile.id, course_id=course.id).first()
    if not existing:
        db.session.add(Enrollment(student_id=profile.id, course_id=course.id, is_active=True))
    elif not existing.is_active:
        existing.is_active = True


def get_eligible_active_sessions_for_student(profile: StudentProfile) -> List[AttendanceSession]:
    """Return all active attendance sessions that the student is strictly eligible for."""
    if not profile:
        return []
    active_sessions = AttendanceSession.query.filter_by(is_active=True).order_by(
        AttendanceSession.session_date.desc(), AttendanceSession.start_time.desc()
    ).all()
    return [s for s in active_sessions if is_student_eligible_for_session(profile, s)]


def mark_late_if_applicable(record: AttendanceRecord, session: AttendanceSession) -> None:
    """
    Auto-detect late arrival: if the student checks in after start_time + late_threshold_minutes,
    mark the record as LATE instead of PRESENT.
    """
    if record.status != AttendanceStatus.PRESENT.value or not record.checkin_timestamp:
        return

    from datetime import timezone as _tz
    session_start = datetime.combine(session.session_date, session.start_time).replace(tzinfo=_tz.utc)
    threshold_delta = __import__('datetime').timedelta(minutes=session.late_threshold_minutes)
    late_cutoff = session_start + threshold_delta

    checkin_ts = record.checkin_timestamp
    if checkin_ts.tzinfo is None:
        checkin_ts = checkin_ts.replace(tzinfo=_tz.utc)

    if checkin_ts > late_cutoff:
        record.status = AttendanceStatus.LATE.value
        record.remarks = (record.remarks or '') + f" [Auto-flagged LATE: arrived {session.late_threshold_minutes}+ min after start]"


def populate_session_records(session: AttendanceSession, default_status: str = AttendanceStatus.ABSENT.value) -> int:
    """
    Automatically populates attendance records for eligible students in the session.
    When academic_year and group_name are specified, matches strictly by
    course + academic_year + group_name. Prevents duplicates if records already exist.
    """
    course_name = session.course.name if session.course else None
    student_ids = set()

    if session.academic_year is not None and session.group_name and course_name in STANDARD_COURSES:
        matching_students = StudentProfile.query.filter_by(
            course=course_name,
            academic_year=session.academic_year,
            group_name=session.group_name
        ).all()
        student_ids.update(sp.id for sp in matching_students)
    else:
        enrollments = Enrollment.query.filter_by(course_id=session.course_id, is_active=True).all()
        for enr in enrollments:
            sp = enr.student_profile
            if not sp:
                continue
            if session.academic_year is not None and sp.academic_year != session.academic_year:
                continue
            if session.group_name and sp.group_name != session.group_name:
                continue
            student_ids.add(sp.id)

    created_count = 0
    for sid in student_ids:
        existing = AttendanceRecord.query.filter_by(
            session_id=session.id,
            student_id=sid
        ).first()

        if not existing:
            record = AttendanceRecord(
                session_id=session.id,
                student_id=sid,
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

    # Per student stats — single aggregated query to avoid N+1
    student_records = {}
    for r in records:
        student_records.setdefault(r.student_id, {'present': 0, 'late': 0, 'absent': 0, 'excused': 0, 'total': 0})
        student_records[r.student_id]['total'] += 1
        if r.status == AttendanceStatus.PRESENT.value:
            student_records[r.student_id]['present'] += 1
        elif r.status == AttendanceStatus.LATE.value:
            student_records[r.student_id]['late'] += 1
        elif r.status == AttendanceStatus.ABSENT.value:
            student_records[r.student_id]['absent'] += 1
        elif r.status == AttendanceStatus.EXCUSED.value:
            student_records[r.student_id]['excused'] += 1

    roster_stats = []
    at_risk_students = []
    for enr in enrollments:
        student = enr.student_profile
        sr = student_records.get(student.id, {'present': 0, 'late': 0, 'absent': 0, 'excused': 0, 'total': 0})
        total = sr['total']
        attended_count = sr['present'] + sr['late']
        eligible_count = total - sr['excused']
        pct = round((attended_count / eligible_count * 100.0), 1) if eligible_count > 0 else 100.0
        is_at_risk = pct < 75.0 and total >= 3

        entry = {
            'student_id': student.id,
            'full_name': student.user.full_name,
            'index_number': student.student_index_number,
            'academic_year': student.academic_year,
            'group_name': student.group_name,
            'stats': {
                'total_sessions': total,
                'present': sr['present'],
                'late': sr['late'],
                'absent': sr['absent'],
                'excused': sr['excused'],
                'attended': attended_count,
                'eligible': eligible_count,
                'percentage': pct,
                'is_at_risk': is_at_risk,
            }
        }
        roster_stats.append(entry)
        if is_at_risk:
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
