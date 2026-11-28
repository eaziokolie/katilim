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
    auth.login('test_admin', 'AdminPass123!')
    with app.app_context():
        t1 = User.query.filter_by(username='test_teacher1').first()
        t2 = User.query.filter_by(username='test_teacher2').first()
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
