import pytest
from datetime import date, time, timedelta
from sqlalchemy.exc import IntegrityError
from app.ext import db
from app.models.academic import Course, StudentProfile
from app.models.attendance import AttendanceSession, AttendanceRecord, AttendanceStatus, SessionStatus, CorrectionRequest, CorrectionStatus
from app.services.attendance_service import populate_session_records, calculate_student_course_attendance, calculate_course_overview


def test_session_creation_and_auto_roster_population(app):
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        session = AttendanceSession(
            course_id=course.id,
            teacher_id=course.teacher_id,
            session_date=date(2026, 11, 10),
            start_time=time(9, 0),
            end_time=time(10, 30),
            title='Lecture 01: Intro to Python',
            status=SessionStatus.COMPLETED.value
        )
        db.session.add(session)
        db.session.commit()

        count = populate_session_records(session, default_status=AttendanceStatus.ABSENT.value)
        assert count == 2  # 2 enrolled students

        records = AttendanceRecord.query.filter_by(session_id=session.id).all()
        assert len(records) == 2
        for r in records:
            assert r.status == AttendanceStatus.ABSENT.value


def test_duplicate_attendance_record_prevention(app):
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        sp = StudentProfile.query.filter_by(student_index_number='11111').first()

        session = AttendanceSession(
            course_id=course.id,
            teacher_id=course.teacher_id,
            session_date=date(2026, 11, 12),
            start_time=time(9, 0),
            end_time=time(10, 30),
            title='Test Duplicate Session',
            status=SessionStatus.COMPLETED.value
        )
        db.session.add(session)
        db.session.commit()

        # Add first record
        rec1 = AttendanceRecord(session_id=session.id, student_id=sp.id, status=AttendanceStatus.PRESENT.value, marked_by_user_id=course.teacher_id)
        db.session.add(rec1)
        db.session.commit()

        # Attempt to add duplicate record for same student and session
        rec2 = AttendanceRecord(session_id=session.id, student_id=sp.id, status=AttendanceStatus.LATE.value, marked_by_user_id=course.teacher_id)
        db.session.add(rec2)

        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_attendance_calculation_with_excused_absence(app):
    """
    Test calculations:
    Suppose 4 sessions:
    - Session 1: Present (1)
    - Session 2: Late (1)
    - Session 3: Absent (1)
    - Session 4: Excused (1)
    Attended = Present (1) + Late (1) = 2
    Eligible = Total (4) - Excused (1) = 3
    Percentage = (2 / 3) * 100 = 66.7% (At Risk, < 75%)
    """
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        sp = StudentProfile.query.filter_by(student_index_number='11111').first()

        statuses = [
            AttendanceStatus.PRESENT.value,
            AttendanceStatus.LATE.value,
            AttendanceStatus.ABSENT.value,
            AttendanceStatus.EXCUSED.value
        ]

        for i, st in enumerate(statuses):
            sess = AttendanceSession(
                course_id=course.id,
                teacher_id=course.teacher_id,
                session_date=date(2026, 11, 1 + i),
                start_time=time(9, 0),
                end_time=time(10, 30),
                title=f"Session {i+1}",
                status=SessionStatus.COMPLETED.value
            )
            db.session.add(sess)
            db.session.flush()

            rec = AttendanceRecord(session_id=sess.id, student_id=sp.id, status=st, marked_by_user_id=course.teacher_id)
            db.session.add(rec)

        db.session.commit()

        stats = calculate_student_course_attendance(sp.id, course.id)
        assert stats['total_sessions'] == 4
        assert stats['present'] == 1
        assert stats['late'] == 1
        assert stats['absent'] == 1
        assert stats['excused'] == 1
        assert stats['attended'] == 2
        assert stats['eligible'] == 3
        assert stats['percentage'] == 66.7
        assert stats['is_at_risk'] is True


def test_correction_request_workflow(client, auth, app):
    # Setup a session and absent record
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        sp = StudentProfile.query.filter_by(student_index_number='11111').first()
        sess = AttendanceSession(
            course_id=course.id,
            teacher_id=course.teacher_id,
            session_date=date(2026, 11, 15),
            start_time=time(9, 0),
            end_time=time(10, 30),
            title='Session to Dispute',
            status=SessionStatus.COMPLETED.value
        )
        db.session.add(sess)
        db.session.flush()

        rec = AttendanceRecord(session_id=sess.id, student_id=sp.id, status=AttendanceStatus.ABSENT.value, marked_by_user_id=course.teacher_id)
        db.session.add(rec)
        db.session.commit()
        record_id = rec.id

    # 1. Student logs in and files a correction dispute
    auth.login('test_stu1', 'StudentPass123!')
    res = client.post(f'/student/records/{record_id}/dispute', data={
        'requested_status': 'present',
        'reason': 'I was present in the front row and turned in my lab exercises.'
    }, follow_redirects=True)
    assert res.status_code == 200
    assert b"Your correction request has been submitted" in res.data
    auth.logout()

    # 2. Teacher logs in and approves the request
    auth.login('test_teacher1', 'TeacherPass123!')
    with app.app_context():
        correction = CorrectionRequest.query.filter_by(record_id=record_id).first()
        req_id = correction.id

    res = client.post(f'/teacher/corrections/{req_id}/review', data={
        'decision': 'approved',
        'review_comment': 'Verified student lab submission in repository.'
    }, follow_redirects=True)
    assert res.status_code == 200

    # 3. Verify record was updated in database
    with app.app_context():
        updated_rec = db.session.get(AttendanceRecord, record_id)
        assert updated_rec.status == AttendanceStatus.PRESENT.value
        assert "Approved correction" in updated_rec.remarks



def test_student_self_checkin_with_timestamp(client, auth, app):
    """Test student signing in, clicking 'Mark Myself Present', and recording an immediate timestamp."""
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        sp = StudentProfile.query.filter_by(student_index_number='11111').first()
        sp_id = sp.id
        # Set session start time in the past so check-in window is open
        sess = AttendanceSession(
            course_id=course.id,
            teacher_id=course.teacher_id,
            session_date=date.today(),
            start_time=time(0, 0),
            end_time=time(23, 59),
            title='Live Class Testing',
            is_active=True,
            late_threshold_minutes=1440,
            status=SessionStatus.COMPLETED.value
        )
        db.session.add(sess)
        db.session.commit()
        session_id = sess.id

    # Student logs in
    auth.login('test_stu1', 'StudentPass123!')

    # Student marks themselves present
    res = client.post(f'/student/sessions/{session_id}/checkin', follow_redirects=True)
    assert res.status_code == 200
    assert b"You have been marked PRESENT" in res.data

    with app.app_context():
        rec = AttendanceRecord.query.filter_by(session_id=session_id, student_id=sp_id).first()
        assert rec is not None
        assert rec.status == AttendanceStatus.PRESENT.value
        assert rec.checkin_timestamp is not None
        assert rec.arrival_time is not None
