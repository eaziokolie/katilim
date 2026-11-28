# KATILIM — Attendance Made Easy

KATILIM is a web-based educational attendance management system designed for students, teachers, and university administrators. It replaces paper sign-in sheets with fast digital check-ins, clear attendance tracking, and an organized dispute review workflow.

Live application: https://katilim.onrender.com

## What KATILIM Does

Students can sign in to view their enrolled courses and subjects, check in to active classes using a teacher-issued 4-digit PIN, monitor their attendance percentage per subject, and submit correction requests for eligible missed or late records.

Teachers can open and close attendance sessions for their assigned courses, academic years, and student groups, mark or update student attendance directly on the class register, review and approve or permanently reject student disputes, view course attendance analytics, and export CSV or printable reports.

Administrators can manage student, teacher, and administrator accounts, bulk import students from CSV, create courses and academic terms, assign students and teachers to specific courses, years, and groups, manage attendance sessions across all teachers, and review system audit logs.

## Technologies Used

KATILIM is built with Python and Flask on the backend, using Flask-SQLAlchemy and Alembic (Flask-Migrate) to manage a PostgreSQL database in production (and SQLite for local development and testing). Authentication and role-based access control are handled with Flask-Login and Werkzeug password hashing, with CSRF protection via Flask-WTF and rate limiting via Flask-Limiter.

The frontend uses HTML5, CSS3, Bootstrap 5, Bootstrap Icons, Inter typography, and Chart.js for course attendance visualizations. The application is served with Gunicorn on Render, and automated tests are written with pytest.

## Attendance Calculation Methodology

Every recorded session for a student receives one of four statuses: Present, Late, Absent, or Excused.

Attended sessions are calculated as Present plus Late. Eligible sessions are calculated as total recorded sessions minus Excused absences, so documented excused absences do not unfairly penalize a student's standing. A student's attendance percentage is Attended sessions divided by Eligible sessions, multiplied by 100. If a student has zero eligible sessions yet, their rate defaults to 100%.

Any student whose attendance rate drops below 75% after at least 3 recorded sessions is automatically flagged as At Risk on student dashboards and course reports.

## Portal Logins

Administrator login is available at `/admin/login`. Use username `admin` and password `admin`.

Teacher login is available at `/teacher/login`. Teacher accounts use password `Teacher123!` with usernames `prof.adebayo`, `prof.kowalska`, `prof.tanaka`, and `prof.morales`.

Student login is available at `/student/login`. Sample student accounts use password `Student123!` with usernames such as `marta.mbeki`, `tomasz.morales`, `henrik.patel`, and `clara.sharma`. New students can also self-register at `/auth/register`.

## Operator & Contact

Operated by Israel Okolie. For questions or support, contact eaziokolie@gmail.com.
