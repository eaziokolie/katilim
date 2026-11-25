import pytest
from datetime import date, time
from app import create_app, db
from app.models.user import User, UserRole
from app.models.academic import AcademicTerm, StudentProfile, Course, Enrollment
from app.models.attendance import AttendanceSession, AttendanceRecord, AttendanceStatus, SessionStatus


@pytest.fixture
def app():
    app = create_app('testing')
    with app.app_context():
        db.create_all()

        # Seed minimal baseline for testing
        term = AcademicTerm(name='Test Term 2026', start_date=date(2026, 10, 1), end_date=date(2027, 2, 28), is_current=True)
        db.session.add(term)

        # Admin
        admin = User(username='test_admin', email='admin@test.com', first_name='Admin', last_name='User', role=UserRole.ADMIN.value)
        admin.set_password('AdminPass123!')
        db.session.add(admin)

        # Teacher 1 & 2
        teacher1 = User(username='test_teacher1', email='teacher1@test.com', first_name='Teacher', last_name='One', role=UserRole.TEACHER.value)
        teacher1.set_password('TeacherPass123!')
        db.session.add(teacher1)

        teacher2 = User(username='test_teacher2', email='teacher2@test.com', first_name='Teacher', last_name='Two', role=UserRole.TEACHER.value)
        teacher2.set_password('TeacherPass123!')
        db.session.add(teacher2)

        # Students
        stu1_user = User(username='test_stu1', email='stu1@test.com', first_name='Student', last_name='Alpha', role=UserRole.STUDENT.value)
        stu1_user.set_password('StudentPass123!')
        db.session.add(stu1_user)

        stu2_user = User(username='test_stu2', email='stu2@test.com', first_name='Student', last_name='Beta', role=UserRole.STUDENT.value)
        stu2_user.set_password('StudentPass123!')
        db.session.add(stu2_user)

        db.session.flush()

        sp1 = StudentProfile(user_id=stu1_user.id, student_index_number='11111', group_name='GRP-A')
        sp2 = StudentProfile(user_id=stu2_user.id, student_index_number='22222', group_name='GRP-B')
        db.session.add_all([sp1, sp2])

        # Course assigned to teacher1
        course = Course(code='CS101', name='Intro to Computer Science', term_id=term.id, teacher_id=teacher1.id)
        db.session.add(course)
        db.session.flush()

        # Enroll student 1 & 2 in course
        db.session.add(Enrollment(student_id=sp1.id, course_id=course.id))
        db.session.add(Enrollment(student_id=sp2.id, course_id=course.id))

        db.session.commit()

        yield app

        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def runner(app):
    return app.test_cli_runner()


class AuthActions:
    def __init__(self, client):
        self._client = client

    def login(self, login='test_admin', password='AdminPass123!'):
        return self._client.post('/auth/login', data={'login': login, 'password': password}, follow_redirects=True)

    def logout(self):
        return self._client.get('/auth/logout', follow_redirects=True)


@pytest.fixture
def auth(client):
    return AuthActions(client)
