from flask import Blueprint, render_template, redirect, url_for
from flask_login import current_user
from app.models.academic import Course, AcademicTerm
from app.models.user import UserRole

main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def index():
    if current_user.is_authenticated:
        if current_user.role == UserRole.ADMIN.value:
            return redirect(url_for('admin.dashboard'))
        elif current_user.role == UserRole.TEACHER.value:
            return redirect(url_for('teacher.dashboard'))
        elif current_user.role == UserRole.STUDENT.value:
            return redirect(url_for('student.dashboard'))

    current_term = AcademicTerm.query.filter_by(is_current=True).first()
    active_courses_count = Course.query.filter_by(is_active=True).count()

    return render_template('main/index.html',
                           current_term=current_term,
                           active_courses_count=active_courses_count)


LEGAL_DOC_VERSION = '1.0'
LEGAL_DOC_UPDATED = 'November 28, 2026'


@main_bp.route('/privacy-policy')
def privacy_policy():
    return render_template(
        'main/privacy_policy.html',
        legal_version=LEGAL_DOC_VERSION,
        legal_updated=LEGAL_DOC_UPDATED,
    )


@main_bp.route('/terms-of-service')
@main_bp.route('/terms-and-conditions')
def terms():
    return render_template(
        'main/terms.html',
        legal_version=LEGAL_DOC_VERSION,
        legal_updated=LEGAL_DOC_UPDATED,
    )

@main_bp.route('/signin')
def signin_select():
    return render_template('main/signin_select.html')

@main_bp.route('/about')
def about():
    return render_template('main/about.html')
