# AttendEase — Web-Based Attendance Management System

**Engineering Diploma Thesis Project**  
*Field: Information Technology (VI PRK Level)*  
*Faculty of Finance and Management, WSB Merito University in Wrocław, Poland*

---

## 1. Overview & Architecture

**AttendEase** is a web-based attendance management system that digitizes classroom attendance tracking for higher education institutions. The system features a multi-tier Model-View-Controller (MVC) architecture built with Python (Flask) and a relational database (PostgreSQL / SQLite).

```
[ Client Browser (HTML5 / Bootstrap 5 / Chart.js) ]
                        │
                        ▼ (HTTP / HTTPS + CSRF Token)
[ Flask Application Layer (Application Factory + Blueprints) ]
    ├── auth_bp      (Session management, password security)
    ├── admin_bp     (User & academic term administration)
    ├── teacher_bp   (Session registers & batch marking)
    ├── student_bp   (Attendance history & dispute workflows)
    └── reports_bp   (Statistical aggregation & CSV export)
                        │
                        ▼ (Flask-SQLAlchemy ORM 2.0)
[ Relational Persistence Layer (PostgreSQL / SQLite) ]
    ├── Users & Student Profiles
    ├── Academic Terms, Courses & Enrollments
    ├── Attendance Sessions & Records
    └── Correction Disputes & Security Audit Logs
```

---

## 2. Technology Stack

- **Backend:** Python 3.14+, Flask 3.1.0
- **Database & ORM:** PostgreSQL / SQLite, Flask-SQLAlchemy 3.1.1, psycopg3
- **Database Migrations:** Flask-Migrate 4.1.0 (Alembic)
- **Authentication & RBAC:** Flask-Login 0.6.3, Werkzeug Security (scrypt/pbkdf2)
- **Forms & CSRF:** Flask-WTF 1.2.2, WTForms 3.2.1
- **Frontend:** HTML5, CSS3, Bootstrap 5.3.3, Bootstrap Icons, Chart.js 4.4.7
- **Testing:** pytest 8.3.4 (Automated Unit & Integration Test Suite)
- **Deployment:** Render / Gunicorn / PostgreSQL

---

## 3. User Roles & Permission Matrix

| Feature / Action | Public Visitor | Student | Teacher | Administrator |
| :--- | :---: | :---: | :---: | :---: |
| View Public Landing & Thesis Info | ✅ | ✅ | ✅ | ✅ |
| Student Self-Registration | ✅ | — | — | — |
| Login / Profile / Password Change | — | ✅ | ✅ | ✅ |
| View Personal Attendance & Standing | — | ✅ | — | — |
| Submit Correction Dispute | — | ✅ | — | — |
| View Assigned Courses & Enrolled Students | — | — | ✅ | ✅ |
| Create Attendance Session | — | — | ✅ (Assigned Only) | ✅ |
| Batch Mark Attendance (Present/Late/Absent/Excused) | — | — | ✅ (Assigned Only) | ✅ |
| Review & Decide on Student Disputes | — | — | ✅ (Assigned Only) | ✅ |
| Manage Users (Create/Edit/Deactivate) | — | — | — | ✅ |
| Manage Courses, Terms & Enrollments | — | — | — | ✅ |
| View Immutable Security Audit Logs | — | — | — | ✅ |
| Export System-Wide CSV Reports | — | — | ✅ (Assigned) | ✅ (All) |

---

## 4. Attendance Calculation Methodology

$$\text{Attended Sessions} = \text{Present} + \text{Late}$$
$$\text{Eligible Sessions} = \text{Total Recorded Sessions} - \text{Excused Absences}$$
$$\text{Attendance Rate (\%)} = \left( \frac{\text{Attended Sessions}}{\text{Eligible Sessions}} \right) \times 100\%$$

- **Excused Absences:** Legitimately documented medical or university-approved absences are excluded from the eligible denominator so that students are not unfairly penalized.
- **At-Risk Warning:** Any student whose course attendance rate falls below **75.0%** (with at least 3 completed course sessions) is automatically flagged as **At Risk** with visible visual warnings across student and instructor dashboards.

---

## 5. Quick Start (Windows Setup)

### Step 1: Open PowerShell and Navigate to Project
```powershell
cd C:\Users\user\.gemini\antigravity\scratch\attendease
```

### Step 2: Activate Virtual Environment
```powershell
.\venv\Scripts\Activate.ps1
```

### Step 3: Run Database Migrations and Seed Demo Data
```powershell
flask db upgrade
flask seed
```

### Step 4: Start the Development Server
```powershell
python run.py
```
Open your browser at: `http://127.0.0.1:5000`

---

## 6. Pre-Configured Demo Accounts (For Evaluation & Defense)

| Role | Username | Password | Full Name & Details |
| :--- | :--- | :--- | :--- |
| **Administrator** | `admin` | `Admin123!` | Jan Kowalski (Admin Officer) |
| **Teacher** | `prof.nowak` | `Teacher123!` | Piotr Nowak (Software Engineering) |
| **Teacher** | `dr.zielinska` | `Teacher123!` | Anna Zielińska (Database Systems) |
| **Student** | `student1` | `Student123!` | Michał Wiśniewski (Index: 54321) |
| **Student** | `student2` | `Student123!` | Katarzyna Wójcik (Index: 54322) |

*(The login screen also provides one-click auto-fill buttons for rapid demonstration during the thesis defense!)*

---

## 7. Running Automated Tests

Run the complete test suite verifying authentication, RBAC boundaries, duplicate prevention, student privacy, calculation formulas, and CSV exports:

```powershell
pytest -v
```

All 16 automated tests run against an isolated in-memory SQLite database to ensure repeatable, deterministic results.

---

## 8. Deployment on Render (PostgreSQL)

1. Push the repository to GitHub.
2. In the Render Dashboard, create a **PostgreSQL Database** instance.
3. Create a new **Web Service** linked to your repository.
4. Set the Build Command:
   ```bash
   pip install -r requirements.txt
   ```
5. Set the Start Command:
   ```bash
   gunicorn run:app
   ```
6. Add Environment Variables:
   - `FLASK_ENV`: `production`
   - `SECRET_KEY`: `(generate a strong random secret key)`
   - `DATABASE_URL`: `(Render PostgreSQL External Connection String)`
   - `SESSION_COOKIE_SECURE`: `True`
7. In the Render Shell, run initial migration & create your administrator:
   ```bash
   flask db upgrade
   flask create-admin
   flask seed
   ```
