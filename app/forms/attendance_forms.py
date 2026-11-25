from flask_wtf import FlaskForm
from wtforms import StringField, SelectField, DateField, TimeField, IntegerField, TextAreaField, SubmitField
from wtforms.validators import DataRequired, NumberRange, Length, Optional
from app.models.attendance import AttendanceStatus, SessionStatus, CorrectionStatus


class AttendanceSessionForm(FlaskForm):
    title = StringField('Session Topic / Title', validators=[DataRequired(), Length(max=150)])
    session_date = DateField('Date', validators=[DataRequired()])
    start_time = TimeField('Start Time', validators=[DataRequired()])
    end_time = TimeField('End Time', validators=[DataRequired()])
    room = StringField('Room / Location', validators=[Optional(), Length(max=50)], default='Lab 204')
    late_threshold_minutes = IntegerField('Late Threshold (minutes)', validators=[DataRequired(), NumberRange(min=1, max=120)], default=15)
    submit = SubmitField('Create Attendance Session')


class AttendanceRecordEditForm(FlaskForm):
    status = SelectField('Attendance Status', choices=[
        (AttendanceStatus.PRESENT.value, 'Present'),
        (AttendanceStatus.LATE.value, 'Late'),
        (AttendanceStatus.ABSENT.value, 'Absent'),
        (AttendanceStatus.EXCUSED.value, 'Excused')
    ], validators=[DataRequired()])
    remarks = StringField('Correction Reason / Remark', validators=[DataRequired(), Length(max=255)])
    submit = SubmitField('Update Record')


class CorrectionRequestForm(FlaskForm):
    requested_status = SelectField('Claimed Status', choices=[
        (AttendanceStatus.PRESENT.value, 'Present'),
        (AttendanceStatus.LATE.value, 'Late'),
        (AttendanceStatus.EXCUSED.value, 'Excused')
    ], validators=[DataRequired()])
    reason = TextAreaField('Detailed Justification / Explanation', validators=[DataRequired(), Length(min=10, max=1000)])
    submit = SubmitField('Submit Correction Request')


class CorrectionReviewForm(FlaskForm):
    decision = SelectField('Decision', choices=[
        (CorrectionStatus.APPROVED.value, 'Approve Request'),
        (CorrectionStatus.REJECTED.value, 'Reject Request')
    ], validators=[DataRequired()])
    review_comment = TextAreaField('Teacher Comment / Reason', validators=[Optional(), Length(max=500)])
    submit = SubmitField('Submit Decision')
