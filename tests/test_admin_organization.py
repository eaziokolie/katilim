from app.ext import db
from app.models.academic import TeacherGroupAssignment
from app.models.user import User


def test_admin_overview_and_grouped_navigation(client, auth):
    auth.login('test_admin', 'AdminPass123!')
    res = client.get('/admin/dashboard')
    assert res.status_code == 200
    # Grouped navigation & overview directory sections
    assert b"People &amp; Groups" in res.data
    assert b"Academics" in res.data
    assert b"System" in res.data
    assert b"Student Group Assignments" in res.data
    assert b"Teacher Group Assignments" in res.data
    assert b"Bulk Import Students (CSV)" in res.data
    assert b"Attendance Sessions" in res.data
    assert b"Institutional Settings" in res.data


def test_unified_teacher_assignments_crud_and_filters(client, auth, app):
    from app.models.academic import AcademicTerm, Course

    auth.login('test_admin', 'AdminPass123!')
    with app.app_context():
        term = AcademicTerm.query.first()
        t1 = User.query.filter_by(username='test_teacher1').first()
        t2 = User.query.filter_by(username='test_teacher2').first()
        db.session.add_all([
            Course(code='IT101', name='Information Technology', term_id=term.id, teacher_id=t1.id, is_active=True),
            Course(code='BA101', name='Business Administration', term_id=term.id, teacher_id=t2.id, is_active=True),
        ])
        db.session.commit()
        t1_id, t2_id = t1.id, t2.id

    # Create two assignments from the unified hub
    res1 = client.post('/admin/teacher-assignments', data={
        'teacher_id': t1_id,
        'course': 'Information Technology',
        'academic_year': 1,
        'group_name': 'Group 1',
        'subject': 'Algorithms',
    }, follow_redirects=True)
    assert res1.status_code == 200
    assert b"Algorithms" in res1.data

    res2 = client.post('/admin/teacher-assignments', data={
        'teacher_id': t2_id,
        'course': 'Business Administration',
        'academic_year': 2,
        'group_name': 'Group 2',
        'subject': 'Macroeconomics',
    }, follow_redirects=True)
    assert res2.status_code == 200
    assert b"Macroeconomics" in res2.data

    # Filter by teacher
    f_teacher = client.get(f'/admin/teacher-assignments?teacher_id={t1_id}')
    assert f_teacher.status_code == 200
    assert b"Algorithms" in f_teacher.data
    assert b"Macroeconomics" not in f_teacher.data

    # Filter by course + year + group
    f_combo = client.get('/admin/teacher-assignments?course=Business+Administration&academic_year=2&group_name=Group+2')
    assert f_combo.status_code == 200
    assert b"Macroeconomics" in f_combo.data
    assert b"Algorithms" not in f_combo.data

    # Filter by subject search
    f_subj = client.get('/admin/teacher-assignments?subject=Algo')
    assert f_subj.status_code == 200
    assert b"Algorithms" in f_subj.data
    assert b"Macroeconomics" not in f_subj.data

    # Delete assignment from unified hub
    with app.app_context():
        a1 = TeacherGroupAssignment.query.filter_by(teacher_id=t1_id, subject='Algorithms').first()
        assert a1 is not None
        a1_id = a1.id

    del_res = client.post(f'/admin/teacher-assignments/{a1_id}/delete', follow_redirects=True)
    assert del_res.status_code == 200
    with app.app_context():
        assert db.session.get(TeacherGroupAssignment, a1_id) is None


def test_audit_logs_filters(client, auth, app):
    from app.models.audit import AuditLog

    auth.login('test_admin', 'AdminPass123!')
    with app.app_context():
        db.session.add(AuditLog(action='CUSTOM_AUDIT_ACTION', details='Unique filter detail XYZ'))
        db.session.commit()

    res = client.get('/admin/audit-logs?action=CUSTOM_AUDIT_ACTION')
    assert res.status_code == 200
    assert b"CUSTOM_AUDIT_ACTION" in res.data
    assert b"Unique filter detail XYZ" in res.data

    res_search = client.get('/admin/audit-logs?search=Unique+filter+detail')
    assert res_search.status_code == 200
    assert b"CUSTOM_AUDIT_ACTION" in res_search.data

    res_none = client.get('/admin/audit-logs?search=nonexistent_audit_xyz_999')
    assert res_none.status_code == 200
    assert b"No audit trail logs recorded yet." in res_none.data


def test_course_bulk_enroll_by_year_and_group(client, auth, app):
    from app.models.academic import AcademicTerm, Course, Enrollment, StudentProfile
    from app.models.user import UserRole

    auth.login('test_admin', 'AdminPass123!')
    with app.app_context():
        term = AcademicTerm.query.first()
        teacher = User.query.filter_by(username='test_teacher1').first()
        new_course = Course(
            code='NEW201',
            name='Software Engineering',
            term_id=term.id,
            teacher_id=teacher.id,
        )
        db.session.add(new_course)

        # Add two students in Year 2, Group 3 and one in Year 1, Group 1
        u_a = User(username='bulk_a', email='bulk_a@test.com', first_name='Bulk', last_name='One', role=UserRole.STUDENT.value)
        u_a.set_password('Student123!')
        u_b = User(username='bulk_b', email='bulk_b@test.com', first_name='Bulk', last_name='Two', role=UserRole.STUDENT.value)
        u_b.set_password('Student123!')
        u_c = User(username='bulk_c', email='bulk_c@test.com', first_name='Bulk', last_name='Other', role=UserRole.STUDENT.value)
        u_c.set_password('Student123!')
        db.session.add_all([u_a, u_b, u_c])
        db.session.flush()

        sp_a = StudentProfile(user_id=u_a.id, student_index_number='88001', course='Software Engineering', academic_year=2, group_name='Group 3')
        sp_b = StudentProfile(user_id=u_b.id, student_index_number='88002', course='Software Engineering', academic_year=2, group_name='Group 3')
        sp_c = StudentProfile(user_id=u_c.id, student_index_number='88003', course='Software Engineering', academic_year=1, group_name='Group 1')
        db.session.add_all([sp_a, sp_b, sp_c])
        db.session.commit()

        cid = new_course.id
        sp_a_id, sp_b_id, sp_c_id = sp_a.id, sp_b.id, sp_c.id

    # Bulk enroll Year 2 + Group 3
    res = client.post(f'/admin/courses/{cid}/enroll-group', data={
        'academic_year': 2,
        'group_name': 'Group 3',
        'program_course': 'Software Engineering',
    }, follow_redirects=True)
    assert res.status_code == 200
    assert b"Enrolled 2 students from Year 2 / Group 3" in res.data

    with app.app_context():
        enrolled_ids = {e.student_id for e in Enrollment.query.filter_by(course_id=cid).all()}
        assert sp_a_id in enrolled_ids
        assert sp_b_id in enrolled_ids
        assert sp_c_id not in enrolled_ids

    # Individual enrollment still works for the remaining student
    res_ind = client.post(f'/admin/courses/{cid}/enroll', data={
        'student_id': sp_c_id,
    }, follow_redirects=True)
    assert res_ind.status_code == 200
    with app.app_context():
        assert Enrollment.query.filter_by(course_id=cid, student_id=sp_c_id).first() is not None


def test_only_admin_created_courses_appear_in_dropdowns(client, auth, app):
    from app.models.academic import Course

    auth.login('test_admin', 'AdminPass123!')
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        cid = course.id

    # Course enrollments dropdown should list ONLY admin-created courses (CS101 -> Intro to Computer Science)
    res = client.get(f'/admin/courses/{cid}/enroll')
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert 'Intro to Computer Science' in html
    assert 'Mechanical Engineering' not in html
    assert 'Civil Engineering' not in html
    assert 'Logistics' not in html
    assert 'Year 1' in html and 'Year 2' in html and 'Year 3' in html
    assert 'Year 4' not in html

    # Student registration dropdown should also only list admin-created courses and available years
    auth.logout()
    reg_res = client.get('/auth/register')
    assert reg_res.status_code == 200
    reg_html = reg_res.get_data(as_text=True)
    assert 'Intro to Computer Science' in reg_html
    assert 'Mechanical Engineering' not in reg_html
    assert 'Logistics' not in reg_html
    assert 'Year 4' not in reg_html


def test_admin_toggle_user_status(client, auth, app):
    auth.login('test_admin', 'AdminPass123!')
    with app.app_context():
        stu = User.query.filter_by(username='test_stu1').first()
        admin = User.query.filter_by(username='test_admin').first()
        stu_id, admin_id = stu.id, admin.id

    # Deactivate student
    res = client.post(f'/admin/users/{stu_id}/toggle-status', follow_redirects=True)
    assert res.status_code == 200
    assert b"deactivated" in res.data
    with app.app_context():
        assert db.session.get(User, stu_id).is_active is False

    # Re-activate student
    res2 = client.post(f'/admin/users/{stu_id}/toggle-status', follow_redirects=True)
    assert res2.status_code == 200
    assert b"activated" in res2.data
    with app.app_context():
        assert db.session.get(User, stu_id).is_active is True

    # Cannot deactivate own admin account
    res_self = client.post(f'/admin/users/{admin_id}/toggle-status', follow_redirects=True)
    assert res_self.status_code == 200
    assert b"cannot deactivate your own" in res_self.data
    with app.app_context():
        assert db.session.get(User, admin_id).is_active is True


def test_admin_permanent_delete_student_and_teacher_preserves_sessions(client, auth, app):
    from datetime import date, time
    from app.models.academic import Course, StudentProfile
    from app.models.attendance import AttendanceSession, AttendanceRecord, AttendanceStatus

    auth.login('test_admin', 'AdminPass123!')
    with app.app_context():
        admin = User.query.filter_by(username='test_admin').first()
        teacher = User.query.filter_by(username='test_teacher1').first()
        stu1 = User.query.filter_by(username='test_stu1').first()
        stu2 = User.query.filter_by(username='test_stu2').first()
        course = Course.query.filter_by(code='CS101').first()

        # Create a session owned by teacher1 with attendance records for stu1 and stu2
        sess = AttendanceSession(
            course_id=course.id,
            teacher_id=teacher.id,
            session_date=date(2026, 11, 20),
            start_time=time(9, 0),
            end_time=time(10, 30),
            title='Preserved Historical Session',
            is_active=False,
        )
        db.session.add(sess)
        db.session.flush()
        rec_stu1 = AttendanceRecord(
            session_id=sess.id,
            student_id=stu1.student_profile.id,
            status=AttendanceStatus.PRESENT.value,
            check_type='self_checked',
            marked_by_user_id=stu1.id,
        )
        rec = AttendanceRecord(
            session_id=sess.id,
            student_id=stu2.student_profile.id,
            status=AttendanceStatus.PRESENT.value,
            marked_by_user_id=teacher.id,
        )
        db.session.add_all([rec_stu1, rec])
        db.session.commit()

        admin_id, teacher_id, stu1_id, sess_id, rec_stu1_id, rec_id, course_id = (
            admin.id, teacher.id, stu1.id, sess.id, rec_stu1.id, rec.id, course.id
        )

    # 1. Cannot permanently delete own admin account
    res_self = client.post(f'/admin/users/{admin_id}/delete-permanent', follow_redirects=True)
    assert res_self.status_code == 200
    assert b"cannot permanently delete your own" in res_self.data
    with app.app_context():
        assert db.session.get(User, admin_id) is not None

    # 2. Permanently delete student account -> removes user & profile, PRESERVES signed attendance snapshot
    res_stu = client.post(f'/admin/users/{stu1_id}/delete-permanent', follow_redirects=True)
    assert res_stu.status_code == 200
    assert b"permanently deleted" in res_stu.data
    with app.app_context():
        assert db.session.get(User, stu1_id) is None
        assert StudentProfile.query.filter_by(user_id=stu1_id).first() is None
        preserved_stu1_rec = db.session.get(AttendanceRecord, rec_stu1_id)
        assert preserved_stu1_rec is not None
        assert preserved_stu1_rec.student_id is None
        assert preserved_stu1_rec.archived_student_name == 'Student Alpha'
        assert preserved_stu1_rec.archived_index_number == '11111'
        assert preserved_stu1_rec.status == AttendanceStatus.PRESENT.value

    # Opening the historical session register still shows the deleted student's signed attendance
    sess_view = client.get(f'/teacher/sessions/{sess_id}/take')
    assert sess_view.status_code == 200
    sess_html = sess_view.get_data(as_text=True)
    assert 'Student Alpha' in sess_html
    assert '11111' in sess_html
    assert 'Account Deleted' in sess_html

    # 3. Permanently delete teacher account -> Option A preserves historical session & attendance record
    res_teacher = client.post(f'/admin/users/{teacher_id}/delete-permanent', follow_redirects=True)
    assert res_teacher.status_code == 200
    assert b"permanently deleted" in res_teacher.data
    with app.app_context():
        assert db.session.get(User, teacher_id) is None
        preserved_sess = db.session.get(AttendanceSession, sess_id)
        preserved_rec = db.session.get(AttendanceRecord, rec_id)
        updated_course = db.session.get(Course, course_id)
        assert preserved_sess is not None
        assert preserved_sess.teacher_id is None
        assert preserved_rec is not None
        assert preserved_rec.marked_by_user_id is None
        assert updated_course.teacher_id is None
