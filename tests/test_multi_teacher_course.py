from datetime import date
from app.ext import db
from app.models.user import User, UserRole
from app.models.academic import AcademicTerm, Course, StudentProfile, TeacherGroupAssignment
from app.models.attendance import AttendanceSession


def test_multiple_teachers_same_course_different_subjects_and_topics(client, auth, app):
    """
    Verify:
    - Two teachers can be assigned to the same course (Information Technology, Year 1, Group 1).
    - Each teacher enters their own subject, lesson topic, date/time, and attendance code.
    - Both sessions coexist without overwriting or blocking each other.
    - Eligible students see both sessions with correct subject, topic, and teacher, and can check in.
    - Students in other groups cannot see or check into either session.
    - Teacher A cannot manage Teacher B's session (403), and an unassigned teacher gets 403.
    """
    with app.app_context():
        term = AcademicTerm.query.first()
        it_course = Course(
            code='INFORMATIO',
            name='Information Technology',
            term_id=term.id,
            teacher_id=None,
            is_active=True,
        )
        db.session.add(it_course)

        t1 = User.query.filter_by(username='test_teacher1').first()
        t2 = User.query.filter_by(username='test_teacher2').first()

        # Third teacher not assigned to IT
        t3 = User(username='test_teacher3', email='teacher3@test.com', first_name='Teacher', last_name='Three', role=UserRole.TEACHER.value, is_active=True)
        t3.set_password('TeacherPass123!')
        db.session.add(t3)
        db.session.flush()

        a1 = TeacherGroupAssignment(
            teacher_id=t1.id, course='Information Technology', academic_year=1, group_name='Group 1', subject='Database Systems'
        )
        a2 = TeacherGroupAssignment(
            teacher_id=t2.id, course='Information Technology', academic_year=1, group_name='Group 1', subject='Web Development'
        )
        a3 = TeacherGroupAssignment(
            teacher_id=t3.id, course='Logistics', academic_year=1, group_name='Group 1', subject='Supply Chain'
        )
        db.session.add_all([a1, a2, a3])

        s_g1 = User(username='it_g1', email='itg1@test.com', first_name='Ewa', last_name='Nowak', role=UserRole.STUDENT.value, is_active=True)
        s_g1.set_password('StudentPass123!')
        s_g2 = User(username='it_g2', email='itg2@test.com', first_name='Jan', last_name='Kowal', role=UserRole.STUDENT.value, is_active=True)
        s_g2.set_password('StudentPass123!')
        db.session.add_all([s_g1, s_g2])
        db.session.flush()

        db.session.add_all([
            StudentProfile(user_id=s_g1.id, student_index_number='88001', course='Information Technology', academic_year=1, year_of_study=1, group_name='Group 1'),
            StudentProfile(user_id=s_g2.id, student_index_number='88002', course='Information Technology', academic_year=1, year_of_study=1, group_name='Group 2'),
        ])
        db.session.commit()
        a1_id, a2_id = a1.id, a2.id
        it_course_id = it_course.id

    today_str = date.today().strftime('%Y-%m-%d')

    # 1. Teacher 1 creates Database Systems / SQL session
    auth.login('test_teacher1', 'TeacherPass123!')
    r1 = client.post('/teacher/sessions/create', data={
        'assignment_id': a1_id,
        'subject': 'Database Systems',
        'title': 'SQL Joins & Indexing',
        'session_date': today_str,
        'start_time': '00:00',
        'end_time': '23:59',
        'room': 'Lab 101',
        'require_pin': '1',
        'checkin_code': '1111',
    }, follow_redirects=True)
    assert r1.status_code == 200
    assert 'Database Systems' in r1.get_data(as_text=True)
    assert 'SQL Joins &amp; Indexing' in r1.get_data(as_text=True) or 'SQL Joins & Indexing' in r1.get_data(as_text=True)
    auth.logout()

    # 2. Teacher 2 creates Web Development / HTML and CSS session for the SAME course & group
    auth.login('test_teacher2', 'TeacherPass123!')
    r2 = client.post('/teacher/sessions/create', data={
        'assignment_id': a2_id,
        'subject': 'Web Development',
        'title': 'HTML and CSS',
        'session_date': today_str,
        'start_time': '00:00',
        'end_time': '23:59',
        'room': 'Lab 102',
        'require_pin': '1',
        'checkin_code': '2222',
    }, follow_redirects=True)
    assert r2.status_code == 200
    assert 'Web Development' in r2.get_data(as_text=True)
    assert 'HTML and CSS' in r2.get_data(as_text=True)

    with app.app_context():
        s1 = AttendanceSession.query.filter_by(title='SQL Joins & Indexing').first()
        s2 = AttendanceSession.query.filter_by(title='HTML and CSS').first()
        assert s1 is not None and s2 is not None
        assert s1.id != s2.id
        assert s1.subject == 'Database Systems'
        assert s2.subject == 'Web Development'
        s1_id, s2_id = s1.id, s2.id

    # Teacher 2 cannot manage Teacher 1's session (403)
    assert client.get(f'/teacher/sessions/{s1_id}/take').status_code == 403
    assert client.post(f'/teacher/sessions/{s1_id}/toggle-active').status_code == 403
    auth.logout()

    # Teacher 1 cannot manage Teacher 2's session (403)
    auth.login('test_teacher1', 'TeacherPass123!')
    assert client.get(f'/teacher/sessions/{s2_id}/take').status_code == 403
    dash1 = client.get('/teacher/dashboard').get_data(as_text=True)
    assert 'SQL Joins' in dash1
    assert 'HTML and CSS' not in dash1
    auth.logout()

    # Teacher 3 (Logistics) cannot access IT course or either session (403)
    auth.login('test_teacher3', 'TeacherPass123!')
    assert client.get(f'/teacher/courses/{it_course_id}').status_code == 403
    assert client.get(f'/teacher/sessions/{s1_id}/take').status_code == 403
    auth.logout()

    # 3. Matching student (IT Year 1 Group 1) sees BOTH sessions and checks into both
    auth.login('it_g1', 'StudentPass123!')
    stu_dash = client.get('/student/dashboard').get_data(as_text=True)
    assert 'Database Systems' in stu_dash
    assert 'SQL Joins' in stu_dash
    assert 'Web Development' in stu_dash
    assert 'HTML and CSS' in stu_dash
    assert 'Teacher One' in stu_dash
    assert 'Teacher Two' in stu_dash

    c1 = client.post(f'/student/sessions/{s1_id}/pin-checkin', data={'pin_code': '1111'}, follow_redirects=True)
    assert 'checked in via PIN' in c1.get_data(as_text=True)
    c2 = client.post(f'/student/sessions/{s2_id}/pin-checkin', data={'pin_code': '2222'}, follow_redirects=True)
    assert 'checked in via PIN' in c2.get_data(as_text=True)

    # Persists on refresh
    refreshed = client.get('/student/dashboard').get_data(as_text=True)
    assert '100.0%' in refreshed
    auth.logout()

    # 4. Student in Group 2 cannot see or check into either session
    auth.login('it_g2', 'StudentPass123!')
    g2_dash = client.get('/student/dashboard').get_data(as_text=True)
    assert 'SQL Joins' not in g2_dash
    assert 'HTML and CSS' not in g2_dash
    blocked = client.post(f'/student/sessions/{s1_id}/pin-checkin', data={'pin_code': '1111'}, follow_redirects=True)
    assert 'not eligible' in blocked.get_data(as_text=True)
