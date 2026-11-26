from app.ext import db
from app.models.user import User, UserRole
from app.models.academic import AcademicTerm, Course, StudentProfile, TeacherGroupAssignment
from app.models.attendance import AttendanceSession


def test_it_teacher_can_create_and_manage_session_without_403(client, auth, app):
    """
    Reproduce and verify fix for 403 Forbidden when an Information Technology teacher
    (assigned via TeacherGroupAssignment) creates a session for a Course whose
    Course.teacher_id is None.
    """
    with app.app_context():
        term = AcademicTerm.query.first()
        teacher1 = User.query.filter_by(username='test_teacher1').first()

        # Pre-existing Information Technology course with teacher_id=None (as in production DB)
        it_course = Course(
            code='INFORMATIO',
            name='Information Technology',
            term_id=term.id,
            teacher_id=None,
            is_active=True,
        )
        db.session.add(it_course)

        # Assign IT Year 1 Group 1 to teacher1
        it_assign = TeacherGroupAssignment(
            teacher_id=teacher1.id,
            course='Information Technology',
            academic_year=1,
            group_name='Group 1',
        )
        db.session.add(it_assign)

        # Create IT Year 1 Group 1 student and IT Year 1 Group 2 student
        u1 = User(username='it_stu1', email='it1@test.com', first_name='IT', last_name='GroupOne', role=UserRole.STUDENT.value, is_active=True)
        u1.set_password('StudentPass123!')
        u2 = User(username='it_stu2', email='it2@test.com', first_name='IT', last_name='GroupTwo', role=UserRole.STUDENT.value, is_active=True)
        u2.set_password('StudentPass123!')
        db.session.add_all([u1, u2])
        db.session.flush()

        db.session.add_all([
            StudentProfile(user_id=u1.id, student_index_number='77001', course='Information Technology', academic_year=1, year_of_study=1, group_name='Group 1'),
            StudentProfile(user_id=u2.id, student_index_number='77002', course='Information Technology', academic_year=1, year_of_study=1, group_name='Group 2'),
        ])
        db.session.commit()
        assign_id = it_assign.id
        it_course_id = it_course.id

    # 1. IT Teacher opens session-creation form and creates session (must NOT 403)
    auth.login('test_teacher1', 'TeacherPass123!')
    get_form = client.get('/teacher/sessions/create')
    assert get_form.status_code == 200
    assert 'Information Technology' in get_form.get_data(as_text=True)

    res = client.post('/teacher/sessions/create', data={
        'assignment_id': assign_id,
        'title': 'IT Lecture 01: Networks',
        'room': 'Lab 101',
        'require_pin': '1',
    }, follow_redirects=True)
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert 'IT Lecture 01: Networks' in html
    assert 'IT GroupOne' in html
    assert 'IT GroupTwo' not in html

    # Persists on teacher dashboard refresh
    dash_res = client.get('/teacher/dashboard')
    assert dash_res.status_code == 200
    assert 'IT Lecture 01: Networks' in dash_res.get_data(as_text=True)

    with app.app_context():
        sess = AttendanceSession.query.filter_by(title='IT Lecture 01: Networks').first()
        assert sess is not None
        sess_id = sess.id
        pin_code = sess.checkin_code
    auth.logout()

    # 2. Unauthorized teacher (test_teacher2) gets 403 on course, session, and foreign assignment
    auth.login('test_teacher2', 'TeacherPass123!')
    assert client.get(f'/teacher/courses/{it_course_id}').status_code == 403
    assert client.get(f'/teacher/sessions/{sess_id}/take').status_code == 403
    assert client.post('/teacher/sessions/create', data={
        'assignment_id': assign_id,
        'title': 'Unauthorized Attempt',
    }).status_code == 403
    auth.logout()

    # 3. Admin can access and manage the session
    auth.login('test_admin', 'AdminPass123!')
    assert client.get(f'/teacher/sessions/{sess_id}/take').status_code == 200
    auth.logout()

    # 4. Matching student (IT Year 1 Group 1) sees session & checks in
    auth.login('it_stu1', 'StudentPass123!')
    stu1_dash = client.get('/student/dashboard')
    assert 'IT Lecture 01: Networks' in stu1_dash.get_data(as_text=True)
    checkin = client.post(f'/student/sessions/{sess_id}/pin-checkin', data={'pin_code': pin_code}, follow_redirects=True)
    assert checkin.status_code == 200
    assert 'checked in via PIN' in checkin.get_data(as_text=True)
    auth.logout()

    # 5. Student in different group (IT Year 1 Group 2) cannot see or check into session
    auth.login('it_stu2', 'StudentPass123!')
    stu2_dash = client.get('/student/dashboard')
    assert 'IT Lecture 01: Networks' not in stu2_dash.get_data(as_text=True)
    blocked = client.post(f'/student/sessions/{sess_id}/pin-checkin', data={'pin_code': pin_code}, follow_redirects=True)
    assert 'not eligible' in blocked.get_data(as_text=True)
