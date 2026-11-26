from datetime import date, time
from app.ext import db
from app.models.academic import Course, TeacherGroupAssignment
from app.models.attendance import AttendanceSession, SessionStatus


def test_teacher_dashboard_renders_real_info_and_active_sessions(client, auth, app):
    """Teacher dashboard shows teacher info, assigned courses, assigned groups, and active session PIN."""
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        assignment = TeacherGroupAssignment(
            teacher_id=course.teacher_id,
            course='Computer Science',
            academic_year=1,
            group_name='GRP-A',
        )
        sess = AttendanceSession(
            course_id=course.id,
            teacher_id=course.teacher_id,
            academic_year=1,
            group_name='GRP-A',
            session_date=date.today(),
            start_time=time(9, 0),
            end_time=time(10, 30),
            title='Teacher UI Test Session',
            room='Room 305',
            status=SessionStatus.SCHEDULED.value,
            is_active=True,
            checkin_code='7391',
        )
        db.session.add_all([assignment, sess])
        db.session.commit()
        sess_id = sess.id
        course_id = course.id

    auth.login('test_teacher1', 'TeacherPass123!')

    # 1. Dashboard
    res = client.get('/teacher/dashboard')
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert 'Teacher One' in html
    assert 'CS101' in html
    assert 'Computer Science' in html
    assert 'GRP-A' in html
    assert 'Teacher UI Test Session' in html
    assert 'PIN: 7391' in html

    # 2. Live register page
    reg_res = client.get(f'/teacher/sessions/{sess_id}/take')
    assert reg_res.status_code == 200
    reg_html = reg_res.get_data(as_text=True)
    assert 'Teacher UI Test Session' in reg_html
    assert 'PIN: 7391' in reg_html
    assert 'Student Alpha' in reg_html

    # 3. Course overview page
    course_res = client.get(f'/teacher/courses/{course_id}')
    assert course_res.status_code == 200
    assert 'Intro to Computer Science' in course_res.get_data(as_text=True)

    # 4. Create session page & corrections page
    create_res = client.get('/teacher/sessions/create')
    assert create_res.status_code == 200
    assert 'GRP-A' in create_res.get_data(as_text=True)

    corr_res = client.get('/teacher/corrections')
    assert corr_res.status_code == 200
    assert 'Attendance Correction Requests' in corr_res.get_data(as_text=True)
