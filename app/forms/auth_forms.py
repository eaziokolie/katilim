from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, BooleanField, SubmitField, SelectField, EmailField
from wtforms.validators import DataRequired, Email, Length, EqualTo, ValidationError
from app.models.user import User
from app.services.academic_constants import STANDARD_COURSES, STANDARD_YEARS, STANDARD_GROUPS

COURSES = STANDARD_COURSES
ACADEMIC_YEARS = [f'Year {y}' for y in STANDARD_YEARS]
GROUPS = STANDARD_GROUPS


class LoginForm(FlaskForm):
    login = StringField('Username or Email', validators=[DataRequired(), Length(min=3, max=120)])
    password = PasswordField('Password', validators=[DataRequired()])
    remember_me = BooleanField('Remember Me')
    submit = SubmitField('Sign In')


class StudentRegisterForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired(), Length(min=3, max=64)])
    email = StringField('Email', validators=[DataRequired(), Email(), Length(max=120)])
    first_name = StringField('First Name', validators=[DataRequired(), Length(max=64)])
    last_name = StringField('Last Name', validators=[DataRequired(), Length(max=64)])
    student_index_number = StringField('Student Index Number (e.g. 54321)', validators=[DataRequired(), Length(min=4, max=32)])
    course = SelectField('Course', choices=[(c, c) for c in COURSES], validators=[DataRequired()])
    academic_year = SelectField('Academic Year', choices=[(y, y) for y in ACADEMIC_YEARS], validators=[DataRequired()])
    group_name = SelectField('Group', choices=[(g, g) for g in GROUPS], validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired(), Length(min=6)])
    password_confirm = PasswordField('Confirm Password', validators=[DataRequired(), EqualTo('password', message='Passwords must match')])
    accept_legal = BooleanField(
        'Legal Acknowledgement',
        default=False,
        validators=[DataRequired(message='Please acknowledge that you have read the Terms of Service and Privacy Policy.')]
    )
    submit = SubmitField('Register as Student')

    def validate_username(self, username):
        user = User.query.filter_by(username=username.data).first()
        if user:
            raise ValidationError('Username is already taken.')

    def validate_email(self, email):
        user = User.query.filter_by(email=email.data.lower()).first()
        if user:
            raise ValidationError('Email is already registered.')


class ChangePasswordForm(FlaskForm):
    old_password = PasswordField('Current Password', validators=[DataRequired()])
    new_password = PasswordField('New Password', validators=[DataRequired(), Length(min=6)])
    confirm_new_password = PasswordField('Confirm New Password', validators=[DataRequired(), EqualTo('new_password', message='Passwords must match')])
    submit = SubmitField('Update Password')


class PasswordResetRequestForm(FlaskForm):
    email = EmailField('Email Address', validators=[DataRequired(), Email(), Length(max=120)])
    submit = SubmitField('Send Reset Link')


class PasswordResetForm(FlaskForm):
    password = PasswordField('New Password', validators=[DataRequired(), Length(min=6)])
    confirm_password = PasswordField('Confirm New Password', validators=[DataRequired(), EqualTo('password', message='Passwords must match')])
    submit = SubmitField('Reset Password')
