from app.models.academic import Course


def test_course_report_and_csv_export(client, auth, app):
    auth.login('test_admin', 'AdminPass123!')
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        cid = course.id

    # View HTML Report
    res = client.get(f'/reports/course/{cid}')
    assert res.status_code == 200
    assert b"Attendance Report" in res.data
    assert b"CS101" in res.data

    # Download CSV Export
    csv_res = client.get(f'/reports/course/{cid}/export-csv')
    assert csv_res.status_code == 200
    assert csv_res.mimetype == 'text/csv'
    assert 'attachment; filename=attendease_CS101_report.csv' in csv_res.headers['Content-Disposition']
    assert b"AttendEase - Course Attendance Report" in csv_res.data
    assert b"Index Number,Student Name,Group" in csv_res.data


def test_course_report_status_only_and_roster_filters(client, auth, app):
    auth.login('test_admin', 'AdminPass123!')
    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        cid = course.id

    # Only Status Distribution chart should be present; Student Attendance Distribution removed
    res = client.get(f'/reports/course/{cid}')
    assert res.status_code == 200
    assert b"Status Distribution" in res.data
    assert b'id="statusChart"' in res.data
    assert b"Student Attendance Distribution" not in res.data
    assert b'id="rosterChart"' not in res.data
    assert b"Student Alpha" in res.data
    assert b"Student Beta" in res.data

    # Filter by group only -> shows every student in that group
    res_grp = client.get(f'/reports/course/{cid}?group_name=GRP-A')
    assert res_grp.status_code == 200
    assert b"Student Alpha" in res_grp.data
    assert b"Student Beta" not in res_grp.data

    # Search by student name
    res_name = client.get(f'/reports/course/{cid}?search=beta')
    assert res_name.status_code == 200
    assert b"Student Beta" in res_name.data
    assert b"Student Alpha" not in res_name.data

    # Search by index number
    res_idx = client.get(f'/reports/course/{cid}?search=11111')
    assert res_idx.status_code == 200
    assert b"Student Alpha" in res_idx.data
    assert b"Student Beta" not in res_idx.data

    # Combined group + search (match)
    res_both = client.get(f'/reports/course/{cid}?group_name=GRP-A&search=Alpha')
    assert res_both.status_code == 200
    assert b"Student Alpha" in res_both.data
    assert b"Student Beta" not in res_both.data

    # Combined group + search (no match)
    res_none = client.get(f'/reports/course/{cid}?group_name=GRP-A&search=22222')
    assert res_none.status_code == 200
    assert b"Student Alpha" not in res_none.data
    assert b"Student Beta" not in res_none.data
    assert b"No students match the selected filters." in res_none.data


def test_course_report_scopes_groups_to_teacher_assignments(client, auth, app):
    from app.ext import db
    from app.models.academic import TeacherGroupAssignment
    from app.models.user import User

    with app.app_context():
        course = Course.query.filter_by(code='CS101').first()
        teacher2 = User.query.filter_by(username='test_teacher2').first()
        # Assign teacher2 ONLY to Year 1, GRP-A in CS101 (not GRP-B)
        db.session.add(TeacherGroupAssignment(
            teacher_id=teacher2.id,
            course=course.name,
            academic_year=1,
            group_name='GRP-A',
            subject='Algorithms'
        ))
        db.session.commit()
        cid = course.id

    auth.login('test_teacher2', 'TeacherPass123!')

    # Teacher2 should only see GRP-A students (Student Alpha), never GRP-B (Student Beta)
    res = client.get(f'/reports/course/{cid}')
    assert res.status_code == 200
    assert b"Student Alpha" in res.data
    assert b"Student Beta" not in res.data

    # Even if teacher2 manually queries ?group_name=GRP-B, Student Beta is not returned
    res_other = client.get(f'/reports/course/{cid}?group_name=GRP-B')
    assert res_other.status_code == 200
    assert b"Student Beta" not in res_other.data
    assert b"No students match the selected filters." in res_other.data
