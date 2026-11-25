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


@main_bp.route('/about')
def about():
    return render_template('main/about.html')
