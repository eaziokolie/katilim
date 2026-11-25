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
