from datetime import date, time
from app.ext import db
from app.models.user import User, UserRole
from app.models.academic import AcademicTerm, Course, StudentProfile, TeacherGroupAssignment
from app.models.attendance import (
    AttendanceRecord,
    AttendanceSession,
    AttendanceStatus,
    CorrectionRequest,
    CorrectionStatus,
    SessionStatus,
)


def test_admin_user_manager_combined_filters_and_search(client, auth, app):
    """Admin User Manager filters by course, academic_year, group_name, role, and search together."""
    with app.app_context():
        u_match = User(username='se_y2_g3', email='match.y2g3@test.com', first_name='Nora', last_name='Kowalski', role=UserRole.STUDENT.value, is_active=True)
        u_match.set_password('Pass123!')
        u_other = User(username='se_y2_g1', email='other.y2g1@test.com', first_name='Nora', last_name='Nowak', role=UserRole.STUDENT.value, is_active=True)
        u_other.set_password('Pass123!')
        db.session.add_all([u_match, u_other])
        db.session.flush()
        db.session.add_all([
            StudentProfile(user_id=u_match.id, student_index_number='55001', course='Software Engineering', academic_year=2, year_of_study=2, group_name='Group 3'),
            StudentProfile(user_id=u_other.id, student_index_number='55002', course='Software Engineering', academic_year=2, year_of_study=2, group_name='Group 1'),
        ])
        db.session.commit()

    auth.login('test_admin', 'AdminPass123!')

    # Combined filter: Course + Year 2 + Group 3 + Role Student + Full name search
    res = client.get('/admin/users?course=Software+Engineering&academic_year=2&group_name=Group+3&role=student&search=Nora+Kowalski')
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert 'Nora Kowalski' in html
    assert 'Nora Nowak' not in html
    assert 'test_teacher1' not in html

    # Role filter alone (was previously broken by duplicate hidden role input)
    res_teachers = client.get('/admin/users?role=teacher')
    assert res_teachers.status_code == 200
    t_html = res_teachers.get_data(as_text=True)
    assert 'test_teacher1' in t_html
    assert 'Nora Kowalski' not in t_html

    # Reset (/admin/users) returns all users
    res_all = client.get('/admin/users')
    assert res_all.status_code == 200
    assert 'Nora Kowalski' in res_all.get_data(as_text=True)


def test_admin_and_teacher_session_management_and_delete_permissions(client, auth, app):
    """
    Verify:
    - Admin can view, filter, and delete any teacher's session (cascading records & disputes).
    - Teacher can delete their own session.
    - Teacher gets 403 when attempting to delete another teacher's session.
    """
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        t1 = User.query.filter_by(username='test_teacher1').first()
        t2 = User.query.filter_by(username='test_teacher2').first()
        sp1 = StudentProfile.query.filter_by(student_index_number='11111').first()

        s1 = AttendanceSession(
            course_id=course.id, teacher_id=t1.id, academic_year=1, group_name='Group 1',
            subject='Algorithms', title='T1 Own Session', session_date=date(2026, 11, 20),
            start_time=time(9, 0), end_time=time(10, 30), is_active=True, status=SessionStatus.SCHEDULED.value,
        )
        s2 = AttendanceSession(
            course_id=course.id, teacher_id=t1.id, academic_year=1, group_name='Group 2',
            subject='Data Structures', title='T1 Admin Delete Session', session_date=date(2026, 11, 21),
            start_time=time(11, 0), end_time=time(12, 30), is_active=False, status=SessionStatus.COMPLETED.value,
        )
        db.session.add_all([s1, s2])
        db.session.flush()

        rec2 = AttendanceRecord(session_id=s2.id, student_id=sp1.id, status=AttendanceStatus.ABSENT.value, marked_by_user_id=t1.id)
        db.session.add(rec2)
        db.session.flush()
        disp2 = CorrectionRequest(record_id=rec2.id, student_id=sp1.id, requested_status='present', reason='Test dispute for cascade')
        db.session.add(disp2)
        db.session.commit()

        s1_id, s2_id, t1_id = s1.id, s2.id, t1.id

    # 1. Teacher 2 cannot delete Teacher 1's session (403)
    auth.login('test_teacher2', 'TeacherPass123!')
    forbidden = client.post(f'/teacher/sessions/{s1_id}/delete')
    assert forbidden.status_code == 403
    auth.logout()

    # 2. Teacher 1 can delete their own session
    auth.login('test_teacher1', 'TeacherPass123!')
    own_del = client.post(f'/teacher/sessions/{s1_id}/delete', follow_redirects=True)
    assert own_del.status_code == 200
    assert 'has been deleted' in own_del.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(AttendanceSession, s1_id) is None
    auth.logout()

    # 3. Admin filters /admin/sessions and deletes s2 (cascading AttendanceRecord & CorrectionRequest)
    auth.login('test_admin', 'AdminPass123!')
    filt = client.get(f'/admin/sessions?teacher_id={t1_id}&subject=Data+Structures&academic_year=1&group_name=Group+2&session_date=2026-11-21&status=closed')
    assert filt.status_code == 200
    assert 'T1 Admin Delete Session' in filt.get_data(as_text=True)

    adm_del = client.post(f'/admin/sessions/{s2_id}/delete', follow_redirects=True)
    assert adm_del.status_code == 200
    assert 'associated records were deleted' in adm_del.get_data(as_text=True)

    with app.app_context():
        assert db.session.get(AttendanceSession, s2_id) is None
        assert AttendanceRecord.query.filter_by(session_id=s2_id).count() == 0
        assert CorrectionRequest.query.count() == 0


def test_rejected_dispute_permanently_closed_and_student_status_filter(client, auth, app):
    """
    Verify:
    - Rejected dispute permanently blocks resubmission on that attendance record (frontend + backend).
    - Original rejection history is preserved.
    - Student can still dispute another eligible record, and pending duplicates are blocked.
    - Student dashboard status filter works server-side.
    """
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        sp1 = StudentProfile.query.filter_by(student_index_number='11111').first()
        t1 = User.query.filter_by(username='test_teacher1').first()

        s_a = AttendanceSession(
            course_id=course.id, teacher_id=t1.id, subject='Algorithms', title='Session A',
            session_date=date(2026, 11, 10), start_time=time(9, 0), end_time=time(10, 30), is_active=False,
        )
        s_b = AttendanceSession(
            course_id=course.id, teacher_id=t1.id, subject='Algorithms', title='Session B',
            session_date=date(2026, 11, 11), start_time=time(9, 0), end_time=time(10, 30), is_active=False,
        )
        s_c = AttendanceSession(
            course_id=course.id, teacher_id=t1.id, subject='Algorithms', title='Session C Present',
            session_date=date(2026, 11, 12), start_time=time(9, 0), end_time=time(10, 30), is_active=False,
        )
        db.session.add_all([s_a, s_b, s_c])
        db.session.flush()

        rec_a = AttendanceRecord(session_id=s_a.id, student_id=sp1.id, status=AttendanceStatus.ABSENT.value, marked_by_user_id=t1.id)
        rec_b = AttendanceRecord(session_id=s_b.id, student_id=sp1.id, status=AttendanceStatus.ABSENT.value, marked_by_user_id=t1.id)
        rec_c = AttendanceRecord(session_id=s_c.id, student_id=sp1.id, status=AttendanceStatus.PRESENT.value, marked_by_user_id=t1.id)
        db.session.add_all([rec_a, rec_b, rec_c])
        db.session.commit()
        rec_a_id, rec_b_id, course_id = rec_a.id, rec_b.id, course.id

    # 1. Student submits dispute for Session A
    auth.login('test_stu1', 'StudentPass123!')
    res_sub = client.post(f'/student/records/{rec_a_id}/dispute', data={
        'requested_status': 'present',
        'reason': 'I attended the lecture in the back row.',
    }, follow_redirects=True)
    assert res_sub.status_code == 200
    assert 'submitted to your teacher' in res_sub.get_data(as_text=True)

    # Duplicate pending submission blocked
    res_dup_pending = client.post(f'/student/records/{rec_a_id}/dispute', data={
        'requested_status': 'present',
        'reason': 'Trying to submit a duplicate pending dispute.',
    }, follow_redirects=True)
    assert 'already have an active pending correction request' in res_dup_pending.get_data(as_text=True)
    auth.logout()

    # 2. Teacher rejects the dispute for Session A
    auth.login('test_teacher1', 'TeacherPass123!')
    with app.app_context():
        req_a = CorrectionRequest.query.filter_by(record_id=rec_a_id).first()
        req_a_id = req_a.id
    client.post(f'/teacher/corrections/{req_a_id}/review', data={
        'decision': 'rejected',
        'review_comment': 'No attendance sign-in verified.',
    }, follow_redirects=True)
    auth.logout()

    # 3. Student cannot re-dispute Session A (frontend & backend), history preserved, CAN dispute Session B
    auth.login('test_stu1', 'StudentPass123!')
    dash_html = client.get('/student/dashboard?status=absent').get_data(as_text=True)
    assert 'Session A' in dash_html
    assert 'Session B' in dash_html
    assert 'Session C Present' not in dash_html  # Server-side status filter works!
    assert 'Dispute Closed' in dash_html
    assert f'/student/records/{rec_a_id}/dispute' not in dash_html
    assert f'/student/records/{rec_b_id}/dispute' in dash_html

    course_html = client.get(f'/student/courses/{course_id}').get_data(as_text=True)
    assert 'Dispute Closed' in course_html
    assert f'/student/records/{rec_a_id}/dispute' not in course_html

    # Direct GET and POST to rejected record dispute are blocked on backend
    blocked_get = client.get(f'/student/records/{rec_a_id}/dispute', follow_redirects=True)
    assert 'rejected and is permanently closed' in blocked_get.get_data(as_text=True)
    blocked_post = client.post(f'/student/records/{rec_a_id}/dispute', data={
        'requested_status': 'excused',
        'reason': 'Trying again after rejection.',
    }, follow_redirects=True)
    assert 'rejected and is permanently closed' in blocked_post.get_data(as_text=True)

    # Original rejection history preserved and no second dispute created for rec_a
    with app.app_context():
        reqs_a = CorrectionRequest.query.filter_by(record_id=rec_a_id).all()
        assert len(reqs_a) == 1
        assert reqs_a[0].status == CorrectionStatus.REJECTED.value
        assert reqs_a[0].review_comment == 'No attendance sign-in verified.'

    # Student CAN still dispute Session B
    res_b = client.post(f'/student/records/{rec_b_id}/dispute', data={
        'requested_status': 'excused',
        'reason': 'Medical appointment documentation attached.',
    }, follow_redirects=True)
    assert res_b.status_code == 200
    assert 'submitted to your teacher' in res_b.get_data(as_text=True)
