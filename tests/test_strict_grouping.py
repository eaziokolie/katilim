from datetime import date, time
from app.ext import db
from app.models.user import User, UserRole
from app.models.academic import StudentProfile, TeacherGroupAssignment
from app.models.attendance import AttendanceRecord, AttendanceSession, AttendanceStatus


def _create_student(username, first_name, last_name, index_no, course, year, group):
    user = User(
        username=username,
        email=f"{username}@test.com",
        first_name=first_name,
        last_name=last_name,
        role=UserRole.STUDENT.value,
        is_active=True,
    )
    user.set_password('StudentPass123!')
    db.session.add(user)
    db.session.flush()
    sp = StudentProfile(
        user_id=user.id,
        student_index_number=index_no,
        course=course,
        academic_year=year,
        year_of_study=year,
        group_name=group,
    )
    db.session.add(sp)
    db.session.flush()
    return user, sp


def test_strict_3_field_grouping_and_admin_assignments(client, auth, app):
    """
    Verify all 10 strict grouping requirements:
    - SE Y1 G1, SE Y1 G2, SE Y2 G1, and Logistics Y1 G1 are completely isolated.
    - Admin assigns/updates students; assignments persist across logout/login.
    - Teachers create sessions for a specific (course, year, group).
    - Roster & eligibility match all 3 fields; other groups/years/courses are blocked on server.
    - Reassigning a student updates future eligibility while preserving past attendance records.
    - Students cannot modify their own assignments (403).
    """
    with app.app_context():
        from app.models.academic import AcademicTerm, Course
        term = AcademicTerm.query.first()
        teacher1 = User.query.filter_by(username='test_teacher1').first()
        db.session.add_all([
            Course(code='SE101', name='Software Engineering', term_id=term.id, teacher_id=teacher1.id, is_active=True),
            Course(code='LOG101', name='Logistics', term_id=term.id, teacher_id=teacher1.id, is_active=True),
        ])
        db.session.flush()

        _, sp_se_y1_g1 = _create_student('stu_se_1_1', 'Alice', 'One', '90001', 'Software Engineering', 1, 'Group 1')
        _, sp_se_y1_g2 = _create_student('stu_se_1_2', 'Bob', 'Two', '90002', 'Software Engineering', 1, 'Group 2')
        _, sp_se_y2_g1 = _create_student('stu_se_2_1', 'Carol', 'Three', '90003', 'Software Engineering', 2, 'Group 1')
        _, sp_log_y1_g1 = _create_student('stu_log_1_1', 'Dave', 'Four', '90004', 'Logistics', 1, 'Group 1')

        assign_se_y1_g2 = TeacherGroupAssignment(
            teacher_id=teacher1.id,
            course='Software Engineering',
            academic_year=1,
            group_name='Group 2',
        )
        assign_se_y1_g1 = TeacherGroupAssignment(
            teacher_id=teacher1.id,
            course='Software Engineering',
            academic_year=1,
            group_name='Group 1',
        )
        db.session.add_all([assign_se_y1_g2, assign_se_y1_g1])
        db.session.commit()

        id_se_y1_g1 = sp_se_y1_g1.id
        id_se_y1_g2 = sp_se_y1_g2.id
        assign_g2_id = assign_se_y1_g2.id
        assign_g1_id = assign_se_y1_g1.id

    # 1. Admin filters /admin/groups and verifies Group 1 isolation across courses & years
    auth.login('test_admin', 'AdminPass123!')
    res_se_y1_g1 = client.get('/admin/groups?course=Software+Engineering&academic_year=1&group_name=Group+1')
    assert res_se_y1_g1.status_code == 200
    html_g1 = res_se_y1_g1.get_data(as_text=True)
    assert 'Alice One' in html_g1
    assert 'Bob Two' not in html_g1
    assert 'Carol Three' not in html_g1
    assert 'Dave Four' not in html_g1

    # Admin reassigns Bob Two temporarily to Group 3, then back to Group 2, and verifies persistence
    res_assign = client.post('/admin/groups', data={
        'profile_id': id_se_y1_g2,
        'course': 'Software Engineering',
        'academic_year': '1',
        'group_name': 'Group 3',
    }, follow_redirects=True)
    assert res_assign.status_code == 200
    assert 'Group 3' in res_assign.get_data(as_text=True)

    # Logout and login as Admin to confirm persistence
    auth.logout()
    auth.login('test_admin', 'AdminPass123!')
    res_check = client.get('/admin/groups?course=Software+Engineering&academic_year=1&group_name=Group+3')
    assert 'Bob Two' in res_check.get_data(as_text=True)

    # Restore Bob Two to Software Engineering / Year 1 / Group 2
    client.post('/admin/groups', data={
        'profile_id': id_se_y1_g2,
        'course': 'Software Engineering',
        'academic_year': '1',
        'group_name': 'Group 2',
    }, follow_redirects=True)
    auth.logout()

    # 2. Teacher creates an active session for Software Engineering, Year 1, Group 2
    auth.login('test_teacher1', 'TeacherPass123!')
    res_create = client.post('/teacher/sessions/create', data={
        'assignment_id': assign_g2_id,
        'title': 'SE Y1 G2 Lecture',
        'room': 'Room 401',
        'require_pin': '1',
    }, follow_redirects=True)
    assert res_create.status_code == 200
    reg_html = res_create.get_data(as_text=True)
    assert 'Bob Two' in reg_html
    assert 'Alice One' not in reg_html
    assert 'Carol Three' not in reg_html
    assert 'Dave Four' not in reg_html

    with app.app_context():
        sess_g2 = AttendanceSession.query.filter_by(title='SE Y1 G2 Lecture').first()
        assert sess_g2 is not None
        sess_g2_id = sess_g2.id
        pin_g2 = sess_g2.checkin_code
        roster_ids = {r.student_id for r in sess_g2.records.all()}
        assert roster_ids == {id_se_y1_g2}
    auth.logout()

    # 3. Matching student (Bob Two: SE Y1 G2) sees session & checks in
    auth.login('stu_se_1_2', 'StudentPass123!')
    stu_dash = client.get('/student/dashboard')
    assert 'SE Y1 G2 Lecture' in stu_dash.get_data(as_text=True)

    checkin_res = client.post(
        f'/student/sessions/{sess_g2_id}/pin-checkin',
        data={'pin_code': pin_g2},
        follow_redirects=True,
    )
    assert checkin_res.status_code == 200
    assert 'checked in via PIN' in checkin_res.get_data(as_text=True)

    # Student cannot modify own assignment via admin endpoint
    assert client.post('/admin/groups', data={
        'profile_id': id_se_y1_g2,
        'course': 'Logistics',
        'academic_year': '1',
        'group_name': 'Group 1',
    }).status_code == 403
    auth.logout()

    # 4. Students in other group (SE Y1 G1), other year (SE Y2 G1), and other course (Logistics Y1 G1)
    #    must NOT see the session and must be blocked on server if they POST directly
    for other_user in ('stu_se_1_1', 'stu_se_2_1', 'stu_log_1_1'):
        auth.login(other_user, 'StudentPass123!')
        dash_html = client.get('/student/dashboard').get_data(as_text=True)
        assert 'SE Y1 G2 Lecture' not in dash_html

        blocked_pin = client.post(
            f'/student/sessions/{sess_g2_id}/pin-checkin',
            data={'pin_code': pin_g2},
            follow_redirects=True,
        )
        assert 'not eligible' in blocked_pin.get_data(as_text=True)

        blocked_mark = client.post(
            f'/student/sessions/{sess_g2_id}/mark',
            data={'choice': 'present'},
            follow_redirects=True,
        )
        assert 'not eligible' in blocked_mark.get_data(as_text=True)
        auth.logout()

    # 5. Admin reassigns Bob Two to Software Engineering / Year 1 / Group 1
    #    - Existing attendance record in SE Y1 G2 Lecture MUST be preserved
    #    - Future session for SE Y1 G1 MUST include Bob Two
    auth.login('test_admin', 'AdminPass123!')
    client.post('/admin/groups', data={
        'profile_id': id_se_y1_g2,
        'course': 'Software Engineering',
        'academic_year': '1',
        'group_name': 'Group 1',
    }, follow_redirects=True)
    auth.logout()

    with app.app_context():
        preserved = AttendanceRecord.query.filter_by(session_id=sess_g2_id, student_id=id_se_y1_g2).first()
        assert preserved is not None
        assert preserved.status == AttendanceStatus.PRESENT.value

    # Teacher creates new session for SE Y1 Group 1
    auth.login('test_teacher1', 'TeacherPass123!')
    res_g1_sess = client.post('/teacher/sessions/create', data={
        'assignment_id': assign_g1_id,
        'title': 'SE Y1 G1 Lecture',
        'room': 'Room 402',
        'require_pin': '1',
    }, follow_redirects=True)
    g1_html = res_g1_sess.get_data(as_text=True)
    assert 'Alice One' in g1_html
    assert 'Bob Two' in g1_html
    assert 'Carol Three' not in g1_html
    assert 'Dave Four' not in g1_html
    auth.logout()

    # Bob Two now sees SE Y1 G1 Lecture in Active Sessions and cannot check into SE Y1 G2 Lecture
    auth.login('stu_se_1_2', 'StudentPass123!')
    bob_dash = client.get('/student/dashboard').get_data(as_text=True)
    assert 'SE Y1 G1 Lecture' in bob_dash
    blocked_old = client.post(
        f'/student/sessions/{sess_g2_id}/pin-checkin',
        data={'pin_code': pin_g2},
        follow_redirects=True,
    )
    assert 'not eligible' in blocked_old.get_data(as_text=True)
