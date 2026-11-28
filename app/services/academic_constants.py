from flask import has_app_context

STANDARD_COURSES = [
    'Management Information Technology',
    'Business Administration',
    'Medical Informatics',
    'Software Engineering',
    'Health Information Management',
    'Management',
    'Logistics',
    'Mechanical Engineering',
    'Electrical Engineering',
    'Information Technology',
    'Civil Engineering',
    'Computer Science',
    'Marketing',
]

STANDARD_YEARS = [1, 2, 3]

STANDARD_GROUPS = ['Group 1', 'Group 2', 'Group 3', 'Group 4']


def get_available_years() -> list[int]:
    """Return available academic years (Years 1-3 plus any higher years present in DB or settings)."""
    years = set(STANDARD_YEARS)
    if not has_app_context():
        return sorted(years)
    try:
        from app.ext import db
        from app.models.academic import StudentProfile, TeacherGroupAssignment
        from app.models.attendance import AttendanceSession
        from app.models.audit import SystemSetting

        setting = SystemSetting.query.filter_by(key='academic_years').first()
        if setting and setting.value:
            for item in setting.value.split(','):
                s = item.strip()
                if s.isdigit() and int(s) > 0:
                    years.add(int(s))

        for (yr,) in db.session.query(StudentProfile.academic_year).distinct().all():
            if yr and int(yr) > 0:
                years.add(int(yr))
        for (yr,) in db.session.query(TeacherGroupAssignment.academic_year).distinct().all():
            if yr and int(yr) > 0:
                years.add(int(yr))
        for (yr,) in db.session.query(AttendanceSession.academic_year).distinct().all():
            if yr and int(yr) > 0:
                years.add(int(yr))
    except Exception:
        pass
    return sorted(years)


def get_available_groups() -> list[str]:
    """Return all admin-configured groups (defaults to Group 1..4 plus any Admin-added groups)."""
    groups = list(STANDARD_GROUPS)
    if not has_app_context():
        return groups
    try:
        from app.models.audit import SystemSetting
        setting = SystemSetting.query.filter_by(key='academic_groups').first()
        if setting and setting.value:
            for item in setting.value.split(','):
                name = item.strip()
                if name and name not in groups:
                    groups.append(name)
    except Exception:
        pass
    return groups


def add_available_group(group_name: str) -> tuple[bool, str]:
    """Persist a new group name into SystemSetting so Admin can use it across all courses/years."""
    from app.ext import db
    from app.models.audit import SystemSetting

    cleaned = (group_name or '').strip()
    if not cleaned or len(cleaned) > 50:
        return False, 'Group name must be between 1 and 50 characters.'

    current = get_available_groups()
    if cleaned in current:
        return False, f"Group '{cleaned}' already exists."

    current.append(cleaned)
    setting = SystemSetting.query.filter_by(key='academic_groups').first()
    if not setting:
        setting = SystemSetting(key='academic_groups', value=','.join(current))
        db.session.add(setting)
    else:
        setting.value = ','.join(current)
    db.session.commit()
    return True, f"Group '{cleaned}' added successfully."


def get_available_courses() -> list[str]:
    """Return ONLY active Course names created by the Admin in the database."""
    if not has_app_context():
        return []
    try:
        from app.models.academic import Course
        courses = [
            c.name.strip()
            for c in Course.query.filter_by(is_active=True).order_by(Course.name.asc()).all()
            if c.name and c.name.strip()
        ]
        return list(dict.fromkeys(courses))
    except Exception:
        return []
