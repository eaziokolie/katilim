import os
from flask import Flask, render_template, request
from app.config import config_by_name
from app.ext import db, migrate, login_manager, csrf, limiter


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
    limiter.init_app(app)

    # Security headers on every response
    @app.after_request
    def set_security_headers(response):
        if app.config.get('SECURITY_HEADERS', False):
            response.headers['X-Content-Type-Options'] = 'nosniff'
            response.headers['X-Frame-Options'] = 'DENY'
            response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
            response.headers['X-XSS-Protection'] = '1; mode=block'
            if app.config.get('SESSION_COOKIE_SECURE'):
                response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
            csp = app.config.get('CONTENT_SECURITY_POLICY')
            if csp:
                response.headers['Content-Security-Policy'] = csp

        # Prevent caching of authenticated pages (back button protection)
        if 'text/html' in response.content_type:
            response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            response.headers['Pragma'] = 'no-cache'
            response.headers['Expires'] = '0'
        return response

    # Register Blueprints
    from app.routes.main import main_bp
    from app.routes.auth import auth_bp, portal_bp
    from app.routes.admin import admin_bp
    from app.routes.teacher import teacher_bp
    from app.routes.student import student_bp
    from app.routes.reports import reports_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(portal_bp)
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
    from app.models.user import User, UserRole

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

    @app.cli.command('init-db')
    def init_db_command():
        """Safely initialize a fresh database or run pending migrations on an existing one."""
        from datetime import date
        from sqlalchemy import inspect as sa_inspect
        from flask_migrate import stamp, upgrade
        from app.models.academic import AcademicTerm

        inspector = sa_inspect(db.engine)
        existing_tables = set(inspector.get_table_names())

        if 'users' not in existing_tables:
            db.create_all()
            stamp(revision='head')
            click.echo("Initialized fresh database schema and stamped Alembic head.")
        else:
            upgrade()
            click.echo("Applied pending database migrations.")

        if AcademicTerm.query.count() == 0:
            term = AcademicTerm(
                name='Academic Year 2026/2027',
                start_date=date(2026, 10, 1),
                end_date=date(2027, 6, 30),
                is_current=True,
            )
            db.session.add(term)
            db.session.commit()
            click.echo("Created default AcademicTerm.")

        # Optional initial Admin bootstrap via Render environment variables (never hardcoded)
        admin_username = os.environ.get('ADMIN_USERNAME', '').strip().lower()
        admin_email = os.environ.get('ADMIN_EMAIL', '').strip().lower()
        admin_password = os.environ.get('ADMIN_PASSWORD', '')
        if admin_username and admin_password:
            if not admin_email:
                admin_email = f"{admin_username}@katilim.edu"
            existing_admin = User.query.filter(
                (User.username == admin_username) | (User.email == admin_email)
            ).first()
            if not existing_admin:
                admin_user = User(
                    username=admin_username,
                    email=admin_email,
                    first_name='System',
                    last_name='Administrator',
                    role=UserRole.ADMIN.value,
                    is_active=True,
                )
                admin_user.set_password(admin_password)
                db.session.add(admin_user)
                db.session.commit()
                click.echo(f"Bootstrapped initial Admin account '{admin_username}'.")

    return app
