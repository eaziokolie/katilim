from app.models.user import User, UserRole
from app.models.academic import StudentProfile


def test_password_hashing(app):
    with app.app_context():
        user = User(username='hash_test', email='hash@test.com', first_name='A', last_name='B')
        user.set_password('Secret123!')
        assert user.password_hash != 'Secret123!'
        assert user.check_password('Secret123!') is True
        assert user.check_password('WrongPass') is False


def test_login_successful(client, auth):
    res = auth.login('test_admin', 'AdminPass123!')
    assert res.status_code == 200
    assert b"Administrative" in res.data


def test_login_invalid_password(client, auth):
    res = auth.login('test_admin', 'WrongPassword!')
    assert res.status_code == 200
    assert b"Invalid username/email or password" in res.data


def test_student_self_registration(client, app):
    res = client.post('/auth/register', data={
        'username': 'newstudent',
        'email': 'newstudent@wsb.wroclaw.pl',
        'first_name': 'Tomasz',
        'last_name': 'Nowak',
        'student_index_number': '99887',
        'course': 'Intro to Computer Science',
        'academic_year': 'Year 1',
        'group_name': 'Group 1',
        'password': 'StudentPassword123!',
        'password_confirm': 'StudentPassword123!'
    }, follow_redirects=True)

    assert res.status_code == 200
    assert b"Your student account has been created successfully" in res.data

    with app.app_context():
        user = User.query.filter_by(username='newstudent').first()
        assert user is not None
        assert user.role == UserRole.STUDENT.value
        assert user.student_profile is not None
        assert user.student_profile.student_index_number == '99887'


def test_logout(client, auth):
    auth.login('test_admin', 'AdminPass123!')
    res = auth.logout()
    assert res.status_code == 200
    assert b"You have been logged out safely" in res.data
