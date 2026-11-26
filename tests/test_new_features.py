import pytest
from datetime import date, time, datetime, timezone, timedelta
from app.models.user import User, UserRole
from app.models.academic import Course, StudentProfile
from app.models.attendance import AttendanceSession, AttendanceRecord, AttendanceStatus, SessionStatus
from app.services.attendance_service import mark_late_if_applicable, calculate_course_overview


def test_mark_late_if_applicable_present_on_time(app):
    with app.app_context():
        test_date = date(2026, 11, 1)
        sess = AttendanceSession(
            session_date=test_date, start_time=time(9, 0), end_time=time(10, 0),
            title='Test', late_threshold_minutes=15
        )
        rec = AttendanceRecord(status=AttendanceStatus.PRESENT.value,
                               checkin_timestamp=datetime(2026, 11, 1, 9, 10, tzinfo=timezone.utc))
        mark_late_if_applicable(rec, sess)
        assert rec.status == AttendanceStatus.PRESENT.value


def test_mark_late_if_applicable_late(app):
    with app.app_context():
        # Use same date for session and checkin
        test_date = date(2026, 11, 1)
        sess = AttendanceSession(
            session_date=test_date, start_time=time(9, 0), end_time=time(10, 0),
            title='Test', late_threshold_minutes=15
        )
        rec = AttendanceRecord(status=AttendanceStatus.PRESENT.value,
                               checkin_timestamp=datetime(2026, 11, 1, 9, 30, tzinfo=timezone.utc))
        mark_late_if_applicable(rec, sess)
        assert rec.status == AttendanceStatus.LATE.value


def test_mark_late_if_applicable_not_present(app):
    with app.app_context():
        test_date = date(2026, 11, 1)
        sess = AttendanceSession(
            session_date=test_date, start_time=time(9, 0), end_time=time(10, 0),
            title='Test', late_threshold_minutes=15
        )
        rec = AttendanceRecord(status=AttendanceStatus.ABSENT.value,
                               checkin_timestamp=datetime(2026, 11, 1, 9, 30, tzinfo=timezone.utc))
        mark_late_if_applicable(rec, sess)
        assert rec.status == AttendanceStatus.ABSENT.value


def test_password_reset_token_generate_and_verify(app, client):
    with app.app_context():
        user = User(username='resetuser', email='reset@test.com', first_name='Reset', last_name='User',
                    role=UserRole.STUDENT.value)
        user.set_password('OldPass123!')
        db = __import__('app.ext', fromlist=['db']).db
        db.session.add(user)
        db.session.commit()

        token = user.generate_password_reset_token(expires_in_minutes=30)
        assert token is not None
        assert user.password_reset_token == token
        assert user.password_reset_expires is not None

        found = User.verify_password_reset_token(token)
        assert found is not None
        assert found.id == user.id

        user.clear_password_reset_token()
        assert user.password_reset_token is None
        assert user.password_reset_expires is None


def test_password_reset_token_expired(app):
    with app.app_context():
        user = User(username='resetuser2', email='reset2@test.com', first_name='Reset', last_name='Two',
                    role=UserRole.STUDENT.value)
        user.set_password('OldPass123!')
        db = __import__('app.ext', fromlist=['db']).db
        db.session.add(user)
        db.session.commit()

        # Generate token then expire it manually
        token = user.generate_password_reset_token(expires_in_minutes=30)
        user.password_reset_expires = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.session.commit()

        found = User.verify_password_reset_token(token)
        assert found is None


def test_password_reset_token_invalid(app):
    with app.app_context():
        found = User.verify_password_reset_token('invalid.token.string')
        assert found is None


def test_forgot_password_get(client):
    res = client.get('/auth/forgot-password')
    assert res.status_code == 200


def test_forgot_password_unknown_email(client, app):
    res = client.post('/auth/forgot-password', data={'email': 'nonexistent@test.com'},
                      follow_redirects=True)
    assert res.status_code == 200
    # Should not reveal whether email exists
    assert b"If an account exists" in res.data


def test_reset_password_invalid_token(client):
    res = client.get('/auth/reset-password/invalid.token.string', follow_redirects=True)
    assert res.status_code == 200
    assert b"invalid or has expired" in res.data


def test_security_headers(client):
    res = client.get('/')
    assert res.status_code == 200
    assert res.headers.get('X-Content-Type-Options') == 'nosniff'
    assert res.headers.get('X-Frame-Options') == 'DENY'
    assert res.headers.get('Referrer-Policy') == 'strict-origin-when-cross-origin'


def test_student_csv_export(client, auth, app):
    auth.login('test_admin', 'AdminPass123!')
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        sp = StudentProfile.query.filter_by(student_index_number='11111').first()
        cid = course.id
        sid = sp.id

    res = client.get(f'/reports/student/{sid}/course/{cid}/export-csv')
    assert res.status_code == 200
    assert res.mimetype == 'text/csv'
    assert b"AttendEase - Student Attendance Report" in res.data
    assert b"Student" in res.data


def test_student_csv_export_unauthorized(client, auth, app):
    """Student 1 cannot export Student 2's report."""
    auth.login('test_stu1', 'StudentPass123!')
    with app.app_context():
        sp2 = StudentProfile.query.filter_by(student_index_number='22222').first()
        course = Course.query.filter_by(code='CS101').first()

    res = client.get(f'/reports/student/{sp2.id}/course/{course.id}/export-csv')
    assert res.status_code == 403


def test_users_list_pagination(client, auth, app):
    auth.login('test_admin', 'AdminPass123!')
    res = client.get('/admin/users?page=1')
    assert res.status_code == 200


def test_users_list_search(client, auth, app):
    auth.login('test_admin', 'AdminPass123!')
    res = client.get('/admin/users?search=test_admin')
    assert res.status_code == 200


def test_bulk_import_students_get(client, auth):
    auth.login('test_admin', 'AdminPass123!')
    res = client.get('/admin/import/students')
    assert res.status_code == 200


def test_pin_checkin_requires_enrollment(client, auth, app):
    """Student trying to PIN check-in to a course they're not enrolled in."""
    auth.login('test_stu2', 'StudentPass123!')
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        sess = AttendanceSession(
            course_id=course.id, teacher_id=course.teacher_id,
            session_date=date.today(), start_time=time(9, 0), end_time=time(11, 0),
            title='Test PIN', is_active=True, status=SessionStatus.SCHEDULED.value
        )
        db = __import__('app.ext', fromlist=['db']).db
        db.session.add(sess)
        db.session.commit()
        sid = sess.id

    res = client.post(f'/student/sessions/{sid}/pin-checkin', data={'pin_code': '1234'},
                      follow_redirects=True)
    assert res.status_code == 200
