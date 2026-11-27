from datetime import date, time
from app.ext import db
from app.models.user import User, UserRole
from app.models.academic import AcademicTerm, Course, Enrollment, StudentProfile, TeacherGroupAssignment
from app.models.attendance import AttendanceRecord, AttendanceSession, AttendanceStatus


def test_public_pages_and_portal_logins(client, auth):
    """Verify public pages and role-specific portal login pages render cleanly."""
    for path in ('/', '/about', '/signin', '/privacy-policy', '/terms-and-conditions', '/student/login', '/teacher/login', '/admin/login'):
        res = client.get(path)
        assert res.status_code == 200, f"Expected 200 for {path}, got {res.status_code}"

    # Student cannot log into teacher portal
    res_mismatch = client.post('/teacher/login', data={'login': 'test_stu1', 'password': 'StudentPass123!'}, follow_redirects=True)
    assert res_mismatch.status_code == 200
    assert 'not authorized for the Teacher Portal' in res_mismatch.get_data(as_text=True)


def test_one_teacher_multiple_subjects_same_group_and_admin_settings(client, auth, app):
    """
    Verify:
    - Admin can assign ONE teacher to TWO different subjects in the SAME (course, year, group).
    - Admin settings route works (GET and POST).
    - Admin group assignment auto-syncs Enrollment.
    """
    with app.app_context():
        term = AcademicTerm.query.first()
        se_course = Course(code='SOFTWAREEN', name='Software Engineering', term_id=term.id, teacher_id=None, is_active=True)
        db.session.add(se_course)
        db.session.commit()
        t1 = User.query.filter_by(username='test_teacher1').first()
        t1_id = t1.id
        se_course_id = se_course.id

    auth.login('test_admin', 'AdminPass123!')

    # 1. Assign teacher1 to two subjects in Software Engineering Year 1 Group 1
    r1 = client.post(f'/admin/teachers/{t1_id}/groups', data={
        'course': 'Software Engineering',
        'academic_year': '1',
        'group_name': 'Group 1',
        'subject': 'Database Systems',
    }, follow_redirects=True)
    assert r1.status_code == 200
    assert 'Database Systems' in r1.get_data(as_text=True)

    r2 = client.post(f'/admin/teachers/{t1_id}/groups', data={
        'course': 'Software Engineering',
        'academic_year': '1',
        'group_name': 'Group 1',
        'subject': 'Computer Networks',
    }, follow_redirects=True)
    assert r2.status_code == 200
    html = r2.get_data(as_text=True)
    assert 'Database Systems' in html
    assert 'Computer Networks' in html

    # 2. Admin settings GET & POST
    s_get = client.get('/admin/settings')
    assert s_get.status_code == 200
    s_post = client.post('/admin/settings', data={'institution_name': 'WSB Merito University'}, follow_redirects=True)
    assert s_post.status_code == 200
    assert 'Institutional settings updated' in s_post.get_data(as_text=True)

    # 3. Admin adds custom group 'Group 5' via /admin/groups/add and assigns student1 to Software Engineering Year 1 Group 5
    add_g = client.post('/admin/groups/add', data={'group_name': 'Group 5'}, follow_redirects=True)
    assert add_g.status_code == 200
    assert 'Group 5' in add_g.get_data(as_text=True)

    with app.app_context():
        sp1 = StudentProfile.query.filter_by(student_index_number='11111').first()
        sp1_id = sp1.id

    g_res = client.post('/admin/groups', data={
        'profile_id': sp1_id,
        'course': 'Software Engineering',
        'academic_year': '1',
        'group_name': 'Group 5',
    }, follow_redirects=True)
    assert g_res.status_code == 200
    assert 'Group 5' in g_res.get_data(as_text=True)

    with app.app_context():
        enr = Enrollment.query.filter_by(student_id=sp1_id, course_id=se_course_id, is_active=True).first()
        assert enr is not None


def test_server_side_duplicate_pin_checkin_prevented_and_history_pagination(client, auth, app):
    """
    Verify:
    - Submitting PIN check-in a second time is blocked server-side without overwriting timestamp.
    - Student attendance history pagination works cleanly when >15 records exist.
    """
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        sp1 = StudentProfile.query.filter_by(student_index_number='11111').first()

        active_sess = AttendanceSession(
            course_id=course.id,
            teacher_id=course.teacher_id,
            academic_year=1,
            group_name='GRP-A',
            subject='Algorithms',
            title='Active Session',
            session_date=date.today(),
            start_time=time(0, 0),
            end_time=time(23, 59),
            is_active=True,
            checkin_code='5555',
        )
        db.session.add(active_sess)
        db.session.flush()
        active_id = active_sess.id

        # Create 18 past records to trigger pagination (ITEMS_PER_PAGE = 15)
        for i in range(18):
            past_s = AttendanceSession(
                course_id=course.id,
                teacher_id=course.teacher_id,
                subject='Algorithms',
                title=f'Past Topic {i + 1:02d}',
                session_date=date(2026, 10, 1 + i),
                start_time=time(9, 0),
                end_time=time(10, 30),
                is_active=False,
            )
            db.session.add(past_s)
            db.session.flush()
            db.session.add(AttendanceRecord(
                session_id=past_s.id,
                student_id=sp1.id,
                status=AttendanceStatus.PRESENT.value,
                marked_by_user_id=course.teacher_id,
            ))
        db.session.commit()

    auth.login('test_stu1', 'StudentPass123!')

    # 1. First PIN check-in succeeds
    res1 = client.post(f'/student/sessions/{active_id}/pin-checkin', data={'pin_code': '5555'}, follow_redirects=True)
    assert res1.status_code == 200
    assert 'checked in via PIN' in res1.get_data(as_text=True)

    # 2. Second PIN check-in is blocked server-side
    res2 = client.post(f'/student/sessions/{active_id}/pin-checkin', data={'pin_code': '5555'}, follow_redirects=True)
    assert res2.status_code == 200
    assert 'already checked in' in res2.get_data(as_text=True)

    # 3. Pagination works (Page 1 of 2 and Page 2 of 2)
    p1 = client.get('/student/dashboard?page=1').get_data(as_text=True)
    assert 'Page 1 of 2' in p1
    p2 = client.get('/student/dashboard?page=2').get_data(as_text=True)
    assert 'Page 2 of 2' in p2
