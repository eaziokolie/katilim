from app.models.academic import Course, StudentProfile


def test_unauthenticated_access_redirects(client):
    res = client.get('/admin/dashboard')
    assert res.status_code == 302
    assert '/auth/login' in res.headers['Location']

    res = client.get('/teacher/dashboard')
    assert res.status_code == 302
    assert '/auth/login' in res.headers['Location']

    res = client.get('/student/dashboard')
    assert res.status_code == 302
    assert '/auth/login' in res.headers['Location']


def test_student_cannot_access_admin_portal(client, auth):
    auth.login('test_stu1', 'StudentPass123!')
    res = client.get('/admin/dashboard')
    assert res.status_code == 403


def test_student_cannot_access_teacher_portal(client, auth):
    auth.login('test_stu1', 'StudentPass123!')
    res = client.get('/teacher/dashboard')
    assert res.status_code == 403


def test_teacher_cannot_access_admin_portal(client, auth):
    auth.login('test_teacher1', 'TeacherPass123!')
    res = client.get('/admin/dashboard')
    assert res.status_code == 403


def test_teacher_cannot_access_unassigned_course(client, auth, app):
    # Teacher 2 attempts to access Teacher 1's course (CS101)
    auth.login('test_teacher2', 'TeacherPass123!')
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        cid = course.id

    res = client.get(f'/teacher/courses/{cid}')
    assert res.status_code == 403


def test_student_privacy_isolation(client, auth, app):
    """Student 1 must NOT be allowed to view Student 2's attendance sheet."""
    auth.login('test_stu1', 'StudentPass123!')
    with app.app_context():
        sp2 = StudentProfile.query.filter_by(student_index_number='22222').first()
        course = Course.query.filter_by(code='CS101').first()
        target_student_id = sp2.id
        target_course_id = course.id

    res = client.get(f'/reports/student/{target_student_id}/course/{target_course_id}')
    assert res.status_code == 403
