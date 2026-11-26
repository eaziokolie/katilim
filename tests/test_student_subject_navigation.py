from datetime import date, time, timedelta
from app.ext import db
from app.models.user import User, UserRole
from app.models.academic import AcademicTerm, Course, StudentProfile, TeacherGroupAssignment
from app.models.attendance import AttendanceRecord, AttendanceSession, AttendanceStatus, SessionStatus


def test_student_subject_topic_session_navigation_and_filtering(client, auth, app):
    """
    Verify Subject -> Topic -> Attendance Session navigation for a Software Engineering student
    with multiple subjects (Database Systems, Web Development, Computer Networks).
    """
    with app.app_context():
        term = AcademicTerm.query.first()
        se_course = Course(
            code='SOFTWAREEN',
            name='Software Engineering',
            term_id=term.id,
            teacher_id=None,
            is_active=True,
        )
        db.session.add(se_course)
        db.session.flush()

        t1 = User.query.filter_by(username='test_teacher1').first()
        t2 = User.query.filter_by(username='test_teacher2').first()
        t3 = User(username='test_teacher_net', email='tnet@test.com', first_name='Net', last_name='Prof', role=UserRole.TEACHER.value, is_active=True)
        t3.set_password('TeacherPass123!')
        db.session.add(t3)
        db.session.flush()

        # Assign 3 subjects to Software Engineering Year 1 Group 1
        db.session.add_all([
            TeacherGroupAssignment(teacher_id=t1.id, course='Software Engineering', academic_year=1, group_name='Group 1', subject='Database Systems'),
            TeacherGroupAssignment(teacher_id=t2.id, course='Software Engineering', academic_year=1, group_name='Group 1', subject='Web Development'),
            TeacherGroupAssignment(teacher_id=t3.id, course='Software Engineering', academic_year=1, group_name='Group 1', subject='Computer Networks'),
        ])

        stu = User(username='se_stu', email='sestu@test.com', first_name='Marek', last_name='Lis', role=UserRole.STUDENT.value, is_active=True)
        stu.set_password('StudentPass123!')
        db.session.add(stu)
        db.session.flush()

        sp = StudentProfile(
            user_id=stu.id,
            student_index_number='66001',
            course='Software Engineering',
            academic_year=1,
            year_of_study=1,
            group_name='Group 1',
        )
        db.session.add(sp)
        db.session.flush()

        # Past history records across two subjects
        past_db = AttendanceSession(
            course_id=se_course.id, teacher_id=t1.id, academic_year=1, group_name='Group 1',
            subject='Database Systems', title='ER Modeling',
            session_date=date.today() - timedelta(days=5), start_time=time(9, 0), end_time=time(10, 30),
            status=SessionStatus.COMPLETED.value, is_active=False,
        )
        past_web = AttendanceSession(
            course_id=se_course.id, teacher_id=t2.id, academic_year=1, group_name='Group 1',
            subject='Web Development', title='Semantic HTML',
            session_date=date.today() - timedelta(days=3), start_time=time(11, 0), end_time=time(12, 30),
            status=SessionStatus.COMPLETED.value, is_active=False,
        )
        # Active sessions for Database Systems and Web Development
        active_db = AttendanceSession(
            course_id=se_course.id, teacher_id=t1.id, academic_year=1, group_name='Group 1',
            subject='Database Systems', title='SQL Joins & Indexing',
            session_date=date.today(), start_time=time(0, 0), end_time=time(23, 59),
            room='Lab 101', status=SessionStatus.SCHEDULED.value, is_active=True, checkin_code='3141',
        )
        active_web = AttendanceSession(
            course_id=se_course.id, teacher_id=t2.id, academic_year=1, group_name='Group 1',
            subject='Web Development', title='CSS Grid & Flexbox',
            session_date=date.today(), start_time=time(0, 0), end_time=time(23, 59),
            room='Lab 102', status=SessionStatus.SCHEDULED.value, is_active=True, checkin_code='2718',
        )
        db.session.add_all([past_db, past_web, active_db, active_web])
        db.session.flush()

        db.session.add_all([
            AttendanceRecord(session_id=past_db.id, student_id=sp.id, status=AttendanceStatus.PRESENT.value, marked_by_user_id=t1.id),
            AttendanceRecord(session_id=past_web.id, student_id=sp.id, status=AttendanceStatus.ABSENT.value, marked_by_user_id=t2.id),
        ])
        db.session.commit()
        active_db_id = active_db.id

    auth.login('se_stu', 'StudentPass123!')

    # 1. All subjects view: shows all 3 subjects as selectable options and active topics under their subjects
    res_all = client.get('/student/dashboard')
    assert res_all.status_code == 200
    html_all = res_all.get_data(as_text=True)
    assert 'Database Systems' in html_all
    assert 'Web Development' in html_all
    assert 'Computer Networks' in html_all
    assert 'Topic: SQL Joins' in html_all
    assert 'Topic: CSS Grid' in html_all
    assert 'ER Modeling' in html_all
    assert 'Semantic HTML' in html_all

    # 2. Select Database Systems: filters topics, active sessions, and history to Database Systems only
    res_db = client.get('/student/dashboard?subject=Database+Systems')
    assert res_db.status_code == 200
    html_db = res_db.get_data(as_text=True)
    assert 'Database Systems &mdash; Topics &amp; Attendance Sessions' in html_db
    assert 'Topic: SQL Joins' in html_db
    assert 'ER Modeling' in html_db
    assert 'Topic: CSS Grid' not in html_db
    assert 'Semantic HTML' not in html_db

    # 3. Check in to Database Systems active session and verify record is associated with Database Systems
    checkin_res = client.post(f'/student/sessions/{active_db_id}/pin-checkin', data={'pin_code': '3141'}, follow_redirects=True)
    assert checkin_res.status_code == 200
    assert 'checked in via PIN' in checkin_res.get_data(as_text=True)

    res_db_after = client.get('/student/dashboard?subject=Database+Systems')
    html_db_after = res_db_after.get_data(as_text=True)
    assert 'Attendance Recorded' in html_db_after
    assert 'Database Systems &mdash; Attendance History' in html_db_after
