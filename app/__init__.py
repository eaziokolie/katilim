import os
from flask import Flask, render_template
from app.config import config_by_name
from app.ext import db, migrate, login_manager, csrf


def create_app(config_name=None):
    """Application factory for AttendEase."""
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')

    app = Flask(__name__)
    app.config.from_object(config_by_name.get(config_name, config_by_name['default']))

    # Initialize extensions
    db.init_app(app)
    from app import models  # Ensure models are registered with SQLAlchemy metadata
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    # Register Blueprints
    from app.routes.main import main_bp
    from app.routes.auth import auth_bp
    from app.routes.admin import admin_bp
    from app.routes.teacher import teacher_bp
    from app.routes.student import student_bp
    from app.routes.reports import reports_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(teacher_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(reports_bp)

    # Error Handlers
    @app.errorhandler(403)
    def forbidden(error):
        return render_template('errors/403.html'), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def internal_server_error(error):
        db.session.rollback()
        return render_template('errors/500.html'), 500

    # Register custom CLI commands
    register_commands(app)

    return app


def register_commands(app):
    """Register custom Flask CLI management commands."""
    import click
    from datetime import date, time, datetime, timezone
    from app.models.user import User, UserRole
    from app.models.academic import AcademicTerm, StudentProfile, Course, Enrollment
    from app.models.attendance import AttendanceSession, AttendanceRecord, AttendanceStatus, SessionStatus, CorrectionRequest, CorrectionStatus
    from app.models.audit import SystemSetting

    @app.cli.command('create-admin')
    @click.option('--username', prompt=True, help='Admin username')
    @click.option('--email', prompt=True, help='Admin email')
    @click.option('--password', prompt=True, hide_input=True, confirmation_prompt=True, help='Admin password')
    def create_admin_command(username, email, password):
        """Create a new administrative user securely."""
        if User.query.filter((User.username == username) | (User.email == email)).first():
            click.echo(f"Error: User with username '{username}' or email '{email}' already exists.")
            return

        admin = User(
            username=username.strip().lower(),
            email=email.strip().lower(),
            first_name='System',
            last_name='Administrator',
            role=UserRole.ADMIN.value,
            is_active=True
        )
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        click.echo(f"Admin account '{username}' created successfully!")

    @app.cli.command('seed')
    def seed_command():
        """Seed initial database records for demonstration and bachelor thesis defense."""
        click.echo("Seeding realistic sample data for AttendEase...")

        # 1. System Settings
        settings = [
            ('institution_name', 'WSB Merito University in Wrocław', 'Institution Name'),
            ('institution_faculty', 'Faculty of Finance and Management', 'Faculty'),
            ('institution_program', 'Information Technology (VI PRK Level)', 'Study Program'),
            ('late_threshold_minutes', '15', 'Threshold in minutes to flag arrival as Late'),
            ('minimum_attendance_rate', '75', 'Attendance percentage threshold below which student is flagged at risk')
        ]
        for key, val, desc in settings:
            if not SystemSetting.query.filter_by(key=key).first():
                db.session.add(SystemSetting(key=key, value=val, description=desc))

        # 2. Academic Term
        term = AcademicTerm.query.filter_by(name='Winter Term 2026/2027').first()
        if not term:
            term = AcademicTerm(
                name='Winter Term 2026/2027',
                start_date=date(2026, 10, 1),
                end_date=date(2027, 2, 28),
                is_current=True
            )
            db.session.add(term)
            db.session.flush()

        # 3. Users: Admin, Teachers, Students
        # Admin
        admin = User.query.filter_by(username='admin').first()
        if not admin:
            admin = User(
                username='admin',
                email='admin@wsb.wroclaw.pl',
                first_name='Jan',
                last_name='Kowalski',
                role=UserRole.ADMIN.value,
                is_active=True
            )
            admin.set_password('Admin123!')
            db.session.add(admin)

        # Teachers
        teacher1 = User.query.filter_by(username='prof.nowak').first()
        if not teacher1:
            teacher1 = User(
                username='prof.nowak',
                email='p.nowak@wsb.wroclaw.pl',
                first_name='Piotr',
                last_name='Nowak',
                role=UserRole.TEACHER.value,
                is_active=True
            )
            teacher1.set_password('Teacher123!')
            db.session.add(teacher1)

        teacher2 = User.query.filter_by(username='dr.zielinska').first()
        if not teacher2:
            teacher2 = User(
                username='dr.zielinska',
                email='a.zielinska@wsb.wroclaw.pl',
                first_name='Anna',
                last_name='Zielińska',
                role=UserRole.TEACHER.value,
                is_active=True
            )
            teacher2.set_password('Teacher123!')
            db.session.add(teacher2)

        db.session.flush()

        # Students
        students_data = [
            ('student1', 'm.wisniewski@student.wsb.wroclaw.pl', 'Michał', 'Wiśniewski', '54321', 'INF-WI-01'),
            ('student2', 'k.wojcik@student.wsb.wroclaw.pl', 'Katarzyna', 'Wójcik', '54322', 'INF-WI-01'),
            ('student3', 't.kaminski@student.wsb.wroclaw.pl', 'Tomasz', 'Kamiński', '54323', 'INF-WI-01'),
            ('student4', 'a.lewandowska@student.wsb.wroclaw.pl', 'Aleksandra', 'Lewandowska', '54324', 'INF-WI-02'),
            ('student5', 'j.dabrowski@student.wsb.wroclaw.pl', 'Jakub', 'Dąbrowski', '54325', 'INF-WI-02')
        ]

        student_profiles = []
        for uname, email, fname, lname, idx_no, grp in students_data:
            stu_user = User.query.filter_by(username=uname).first()
            if not stu_user:
                stu_user = User(
                    username=uname,
                    email=email,
                    first_name=fname,
                    last_name=lname,
                    role=UserRole.STUDENT.value,
                    is_active=True
                )
                stu_user.set_password('Student123!')
                db.session.add(stu_user)
                db.session.flush()

                profile = StudentProfile(
                    user_id=stu_user.id,
                    student_index_number=idx_no,
                    group_name=grp,
                    year_of_study=3
                )
                db.session.add(profile)
                student_profiles.append(profile)
            else:
                student_profiles.append(stu_user.student_profile)

        db.session.flush()

        # 4. Courses
        c1 = Course.query.filter_by(code='INF301').first()
        if not c1:
            c1 = Course(
                code='INF301',
                name='Software Engineering & Architecture',
                description='Methods, design patterns, relational modeling, and clean code for modern software applications.',
                term_id=term.id,
                teacher_id=teacher1.id,
                is_active=True
            )
            db.session.add(c1)

        c2 = Course.query.filter_by(code='INF304').first()
        if not c2:
            c2 = Course(
                code='INF304',
                name='Relational Database Systems',
                description='PostgreSQL administration, relational normalization, indexing, and transactional integrity.',
                term_id=term.id,
                teacher_id=teacher2.id,
                is_active=True
            )
            db.session.add(c2)

        db.session.flush()

        # 5. Enrollments
        for sp in student_profiles:
            if not Enrollment.query.filter_by(student_id=sp.id, course_id=c1.id).first():
                db.session.add(Enrollment(student_id=sp.id, course_id=c1.id))
            if not Enrollment.query.filter_by(student_id=sp.id, course_id=c2.id).first():
                db.session.add(Enrollment(student_id=sp.id, course_id=c2.id))

        db.session.flush()

        # 6. Sample Attendance Sessions & Records for INF301
        sample_sessions = [
            (date(2026, 10, 8), time(8, 15), time(9, 45), 'Lecture 1: Introduction to Agile & Scrum', 'Room 101'),
            (date(2026, 10, 15), time(8, 15), time(9, 45), 'Lecture 2: Requirements Engineering & User Stories', 'Room 101'),
            (date(2026, 10, 22), time(8, 15), time(9, 45), 'Lab 1: UML Diagrams & Architectural Design', 'Lab 204'),
            (date(2026, 10, 29), time(8, 15), time(9, 45), 'Lab 2: Test-Driven Development & Pytest', 'Lab 204'),
        ]

        created_sessions = []
        for sdate, stime, etime, title, rm in sample_sessions:
            sess = AttendanceSession.query.filter_by(course_id=c1.id, session_date=sdate).first()
            if not sess:
                sess = AttendanceSession(
                    course_id=c1.id,
                    teacher_id=teacher1.id,
                    session_date=sdate,
                    start_time=stime,
                    end_time=etime,
                    title=title,
                    room=rm,
                    status=SessionStatus.COMPLETED.value
                )
                db.session.add(sess)
                db.session.flush()
                created_sessions.append(sess)

                # Add records for each enrolled student
                statuses = [
                    AttendanceStatus.PRESENT.value,
                    AttendanceStatus.PRESENT.value,
                    AttendanceStatus.LATE.value,
                    AttendanceStatus.ABSENT.value,
                    AttendanceStatus.EXCUSED.value
                ]
                for idx, sp in enumerate(student_profiles):
                    # Deterministic variation for testing reports and at-risk logic
                    stat = statuses[(idx + created_sessions.index(sess)) % len(statuses)]
                    rec = AttendanceRecord(
                        session_id=sess.id,
                        student_id=sp.id,
                        status=stat,
                        remarks='Medical certificate verified' if stat == AttendanceStatus.EXCUSED.value else None,
                        marked_by_user_id=teacher1.id
                    )
                    db.session.add(rec)

        db.session.commit()
        click.echo("Seeding complete! Initial demo users created:")
        click.echo("  Admin:   admin / Admin123!")
        click.echo("  Teacher: prof.nowak / Teacher123!")
        click.echo("  Teacher: dr.zielinska / Teacher123!")
        click.echo("  Student: student1 / Student123! (Index: 54321)")
        click.echo("  Student: student2 / Student123! (Index: 54322)")
