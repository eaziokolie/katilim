from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SelectField, BooleanField, TextAreaField, DateField, SubmitField
from wtforms.validators import DataRequired, Email, Length, Optional, ValidationError
from app.models.user import User, UserRole
from app.services.academic_constants import STANDARD_COURSES, STANDARD_YEARS, STANDARD_GROUPS


class UserCreateForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired(), Length(min=3, max=64)])
    email = StringField('Email', validators=[DataRequired(), Email(), Length(max=120)])
    first_name = StringField('First Name', validators=[DataRequired(), Length(max=64)])
    last_name = StringField('Last Name', validators=[DataRequired(), Length(max=64)])
    role = SelectField('Role', choices=[
        (UserRole.STUDENT.value, 'Student'),
        (UserRole.TEACHER.value, 'Teacher'),
        (UserRole.ADMIN.value, 'Administrator')
    ], validators=[DataRequired()])
    student_index_number = StringField('Student Index Number (if Student)', validators=[Optional(), Length(max=32)])
    course = SelectField('Course (if Student)', choices=[('', '-- None --')] + [(c, c) for c in STANDARD_COURSES], validators=[Optional()])
    academic_year = SelectField('Academic Year (if Student)', choices=[('', '-- None --')] + [(f'Year {y}', f'Year {y}') for y in STANDARD_YEARS], validators=[Optional()])
    group_name = SelectField('Group (if Student)', choices=[('', '-- None --')] + [(g, g) for g in STANDARD_GROUPS], validators=[Optional()])
    password = PasswordField('Initial Password', validators=[DataRequired(), Length(min=6)])
    is_active = BooleanField('Active Account', default=True)
    submit = SubmitField('Create User')

    def validate_username(self, username):
        if User.query.filter_by(username=username.data).first():
            raise ValidationError('Username already exists.')

    def validate_email(self, email):
        if User.query.filter_by(email=email.data.lower()).first():
            raise ValidationError('Email already exists.')


class UserEditForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired(), Length(min=3, max=64)])
    email = StringField('Email', validators=[DataRequired(), Email(), Length(max=120)])
    first_name = StringField('First Name', validators=[DataRequired(), Length(max=64)])
    last_name = StringField('Last Name', validators=[DataRequired(), Length(max=64)])
    role = SelectField('Role', choices=[
        (UserRole.STUDENT.value, 'Student'),
        (UserRole.TEACHER.value, 'Teacher'),
        (UserRole.ADMIN.value, 'Administrator')
    ], validators=[DataRequired()])
    student_index_number = StringField('Student Index Number (if Student)', validators=[Optional(), Length(max=32)])
    course = SelectField('Course (if Student)', choices=[('', '-- None --')] + [(c, c) for c in STANDARD_COURSES], validators=[Optional()])
    academic_year = SelectField('Academic Year (if Student)', choices=[('', '-- None --')] + [(f'Year {y}', f'Year {y}') for y in STANDARD_YEARS], validators=[Optional()])
    group_name = SelectField('Group (if Student)', choices=[('', '-- None --')] + [(g, g) for g in STANDARD_GROUPS], validators=[Optional()])
    new_password = PasswordField('New Password (leave blank to keep current)', validators=[Optional(), Length(min=6)])
    is_active = BooleanField('Active Account')
    submit = SubmitField('Save Changes')


class TermForm(FlaskForm):
    name = StringField('Term Name (e.g. Winter 2026/2027)', validators=[DataRequired(), Length(max=100)])
    start_date = DateField('Start Date', validators=[DataRequired()])
    end_date = DateField('End Date', validators=[DataRequired()])
    is_current = BooleanField('Set as Current Term', default=False)
    submit = SubmitField('Save Academic Term')


class CourseForm(FlaskForm):
    code = StringField('Course Code (e.g. INF301)', validators=[DataRequired(), Length(max=32)])
    name = StringField('Course Name', validators=[DataRequired(), Length(max=150)])
    description = TextAreaField('Description', validators=[Optional()])
    term_id = SelectField('Academic Term', coerce=int, validators=[DataRequired()])
    teacher_id = SelectField('Assigned Teacher', coerce=int, validators=[Optional()])
    is_active = BooleanField('Active Course', default=True)
    submit = SubmitField('Save Course')


class EnrollmentForm(FlaskForm):
    student_id = SelectField('Select Student', coerce=int, validators=[DataRequired()])
    submit = SubmitField('Enroll Student')
