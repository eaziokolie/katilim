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
    # Registration without ticking acknowledgement checkbox must be rejected
    res_unchecked = client.post('/auth/register', data={
        'username': 'newstudent',
        'email': 'newstudent@wsb.wroclaw.pl',
        'first_name': 'Tomasz',
        'last_name': 'Nowak',
        'student_index_number': '99887',
        'course': 'Intro to Computer Science',
        'academic_year': 'Year 1',
        'group_name': 'Group 1',
        'password': 'StudentPassword123!',
        'password_confirm': 'StudentPassword123!',
    }, follow_redirects=True)
    assert res_unchecked.status_code == 200
    assert b"Please acknowledge that you have read the Terms of Service and Privacy Policy." in res_unchecked.data
    with app.app_context():
        assert User.query.filter_by(username='newstudent').first() is None

    # Registration with acknowledgement checkbox ticked succeeds and records version + timestamp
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
        'password_confirm': 'StudentPassword123!',
        'accept_legal': 'y',
    }, follow_redirects=True)

    assert res.status_code == 200
    assert b"Your student account has been created successfully" in res.data

    with app.app_context():
        user = User.query.filter_by(username='newstudent').first()
        assert user is not None
        assert user.role == UserRole.STUDENT.value
        assert user.student_profile is not None
        assert user.student_profile.student_index_number == '99887'
        assert user.legal_acknowledged_version == '1.0'
        assert user.legal_acknowledged_at is not None


def test_legal_pages_and_auth_links(client):
    # Privacy Policy page — complete, real operator contact, zero placeholders
    priv = client.get('/privacy-policy')
    assert priv.status_code == 200
    assert b"KATILIM Privacy Policy" in priv.data
    assert b"Israel Okolie" in priv.data
    assert b"eaziokolie@gmail.com" in priv.data
    assert b"Render" in priv.data
    assert b"[Placeholder" not in priv.data
    assert b"Pre-Launch Notice" not in priv.data

    # Terms of Service accessible at both /terms-of-service and /terms-and-conditions — zero placeholders
    for path in ('/terms-of-service', '/terms-and-conditions'):
        tos = client.get(path)
        assert tos.status_code == 200
        assert b"KATILIM Terms of Service" in tos.data
        assert b"Israel Okolie" in tos.data
        assert b"eaziokolie@gmail.com" in tos.data
        assert b"[Placeholder" not in tos.data
        assert b"Pre-Launch Notice" not in tos.data

    # Sign-in and Registration pages display clickable legal links
    for auth_path in ('/auth/login', '/student/login', '/teacher/login', '/admin/login', '/auth/register'):
        page = client.get(auth_path)
        assert page.status_code == 200
        assert b'/privacy-policy' in page.data
        assert b'/terms-of-service' in page.data or b'/terms-and-conditions' in page.data


def test_login_blocks_open_redirect(client):
    res = client.post(
        '/auth/login?next=//evil.example.com/phish',
        data={'login': 'test_admin', 'password': 'AdminPass123!'},
        follow_redirects=False,
    )
    assert res.status_code == 302
    assert 'evil.example.com' not in res.headers.get('Location', '')
    assert '/admin/dashboard' in res.headers.get('Location', '')


def test_logout(client, auth):
    auth.login('test_admin', 'AdminPass123!')
    res = auth.logout()
    assert res.status_code == 200
    assert b"You have been logged out safely" in res.data
