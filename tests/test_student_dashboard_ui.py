from datetime import date, datetime, time, timedelta
from app.ext import db
from app.models.academic import Course, Enrollment, StudentProfile
from app.models.attendance import AttendanceRecord, AttendanceSession, AttendanceStatus, SessionStatus


def test_student_dashboard_empty_state_and_profile(client, auth, app):
    """Dashboard shows real student info and empty states when no records or sessions exist."""
    auth.login('test_stu1', 'StudentPass123!')
    res = client.get('/student/dashboard')
    assert res.status_code == 200
    html = res.get_data(as_text=True)

    # Real student details
    assert 'Student Alpha' in html
    assert '11111' in html
    assert 'GRP-A' in html

    # Empty states instead of fake numbers
    assert 'No Attendance Records Yet' in html
    assert 'No Active Attendance Sessions' in html
    assert '100.0%' not in html


def test_student_dashboard_eligible_sessions_and_pin_checkin_flow(client, auth, app):
    """
    Verify:
    - Only eligible sessions (enrolled course, matching year/group) are shown
    - Mark Present button & empty PIN form are rendered without leaking checkin_code
    - Wrong PIN is rejected
    - Correct PIN records attendance, persists on refresh, and prevents duplicate check-in
    """
    now = datetime.now()
    start_t = (now - timedelta(minutes=10)).time().replace(microsecond=0)
    end_t = (now + timedelta(minutes=45)).time().replace(microsecond=0)
    # Handle midnight wrap if test runs near 23:59
    if end_t <= start_t:
        start_t = time(0, 0)
        end_t = time(23, 59)

    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        sp1 = StudentProfile.query.filter_by(student_index_number='11111').first()
        sp1.course = 'Computer Science'
        sp1.academic_year = 1
        sp1.group_name = 'Group 1'

        eligible_sess = AttendanceSession(
            course_id=course.id,
            teacher_id=course.teacher_id,
            academic_year=1,
            group_name='Group 1',
            session_date=date.today(),
            start_time=start_t,
            end_time=end_t,
            title='Eligible Lecture 01',
            room='Room 101',
            status=SessionStatus.SCHEDULED.value,
            is_active=True,
            checkin_code='4821',
        )
        other_group_sess = AttendanceSession(
            course_id=course.id,
            teacher_id=course.teacher_id,
            academic_year=1,
            group_name='Group 2',
            session_date=date.today(),
            start_time=start_t,
            end_time=end_t,
            title='Other Group Lecture',
            room='Room 202',
            status=SessionStatus.SCHEDULED.value,
            is_active=True,
            checkin_code='9999',
        )
        db.session.add_all([eligible_sess, other_group_sess])
        db.session.commit()
        eligible_id = eligible_sess.id

    auth.login('test_stu1', 'StudentPass123!')

    # 1. Eligible session shown, ineligible session hidden, PIN never leaked
    res = client.get('/student/dashboard')
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert 'Eligible Lecture 01' in html
    assert 'Other Group Lecture' not in html
    assert 'Mark Present' in html
    assert '4821' not in html
    assert f'/student/sessions/{eligible_id}/pin-checkin' in html

    # 2. Incorrect PIN is rejected
    bad_res = client.post(
        f'/student/sessions/{eligible_id}/pin-checkin',
        data={'pin_code': '0000'},
        follow_redirects=True,
    )
    assert bad_res.status_code == 200
    assert 'Invalid check-in PIN' in bad_res.get_data(as_text=True)

    # 3. Correct PIN records attendance server-side
    good_res = client.post(
        f'/student/sessions/{eligible_id}/pin-checkin',
        data={'pin_code': '4821'},
        follow_redirects=True,
    )
    assert good_res.status_code == 200
    good_html = good_res.get_data(as_text=True)
    assert 'checked in via PIN' in good_html
    assert 'Attendance Recorded' in good_html

    # 4. Persists on refresh and Mark Present button is no longer shown for that session
    refresh_res = client.get('/student/dashboard')
    assert refresh_res.status_code == 200
    refresh_html = refresh_res.get_data(as_text=True)
    assert 'Attendance Recorded' in refresh_html
    assert 'js-toggle-pin-form' not in refresh_html
    assert '100.0%' in refresh_html


def test_student_expired_session_rejected(client, auth, app):
    """Submitting a PIN for an expired session is rejected with a clear message."""
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        expired_sess = AttendanceSession(
            course_id=course.id,
            teacher_id=course.teacher_id,
            academic_year=1,
            group_name='GRP-A',
            session_date=date.today() - timedelta(days=1),
            start_time=time(9, 0),
            end_time=time(10, 30),
            title='Expired Lecture',
            status=SessionStatus.COMPLETED.value,
            is_active=True,
            checkin_code='1234',
        )
        db.session.add(expired_sess)
        db.session.commit()
        expired_id = expired_sess.id

    auth.login('test_stu1', 'StudentPass123!')
    res = client.post(
        f'/student/sessions/{expired_id}/pin-checkin',
        data={'pin_code': '1234'},
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert 'Check-in window has closed' in res.get_data(as_text=True)
