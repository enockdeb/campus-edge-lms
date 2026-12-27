# Campus Edge LMS

A full-stack Learning Management Platform built with **FastAPI + SQLAlchemy** and a self-contained **vanilla HTML/CSS/JS** single-page frontend.

## Features

### Learning
- Course catalog with search, category/level filters, ratings, duration, and assessment counts
- Lessons with written content, optional video links, and per-lesson completion tracking
- Enrollment management and course progress percentages
- **Quizzes**: multiple-choice questions, points, passing score, attempts, instant scoring, answer hiding for students
- **Assignments**: submissions (text + optional attachment URL), resubmission before grading, instructor scoring & feedback
- **Gradebook**: per-course student grade summary and instructor class gradebook (+ CSV export)
- **Certificates**: earned when 100% of lessons are completed and all published quizzes are passed; unique verification code with public verification
- **Engagement**: pinned announcements, course discussions with replies, star ratings & reviews
- **Dashboard**: personal learning stats, grades view, certificate wallet

### Teaching
- Instructor workspace for courses, lessons, quizzes (dynamic question builder), assignments, announcements, submissions grading, and class gradebook

### Communication & Security
- **Messages**: direct messaging between users with inbox/sent, read tracking, and notifications
- **Notifications**: automatic in-app notifications for enrollments, announcements, submissions/grades, certificates, messages, and account security; optional SMTP email delivery
- **Calendar & events**: course events, deadlines, live sessions, and assignment due dates
- **Parent/guardian**: link parents to students and view linked-student progress, grades, certificates, and upcoming events
- **Account security**: password change, password reset (30-min tokens, SMTP delivery when configured), TOTP MFA ( authenticator app), audit log, and platform settings
- **File uploads**: upload assignment attachments and course files (validated type/size, served locally)

### Administration
- Platform analytics (users, courses, enrollments, assessments, certificates, ratings, category breakdown, recent activity)
- User management (role changes, activation/deactivation, search/filter)
- Parent/guardian link management
- Platform settings (site name, registration toggle, SMTP settings, etc.)
- Audit log of authentication, settings, messaging, and enrollment actions
- All-courses overview including drafts
- CSV exports: enrollments, users, course gradebook

### Roles
| Role | Capabilities |
|---|---|
| `student` | Browse/enroll, lessons & progress, quizzes & assignments, discussions, reviews, grades, certificates |
| `instructor` | All student capabilities + create/manage own courses, lessons, quizzes, assignments, announcements, grade & gradebook |
| `admin` | All instructor capabilities + all courses/users, platform analytics, exports |

## LMS Readiness Checklist (mapped)

> Status legend: **Implemented** = built end-to-end in this codebase (database + API + UI + tests), **External/Operational** = needs an external provider, credentials, infrastructure, or organizational policy (not code missing inside the LMS).

| Area | Status | Notes |
|---|---|---|
| **User management** | Implemented | Student/instructor/admin/parent roles, admin user management, activation/deactivation, profile update, registration toggle, password change & reset. |
| **Course management** | Implemented | Create/edit/publish courses, lessons, categories, levels, enrollment, instructor ownership. |
| **Content delivery** | Implemented | Text lessons, external video/resource URLs, local file uploads with validation. SCORM/xAPI/H5P packages require external package runtime. |
| **Assessment & grading** | Implemented | Quizzes (question bank per quiz, auto-grading, attempts), assignments (manual grading, feedback, file uploads), gradebook, progress tracking. Plagiarism/proctoring require external providers. |
| **Progress tracking** | Implemented | Lesson completion, course %, quiz/assignment results, certificates. |
| **Communication** | Implemented | Announcements, discussions/replies, direct messaging, automatic in-app notifications, optional SMTP email notifications. |
| **Calendar & scheduling** | Implemented | Course events, deadlines, live sessions, calendar feed, assignment due dates. |
| **Parent/guardian** | Implemented | Parent links managed in Admin/Parent views; linked-student progress, enrollments, grades, certificates, and events. |
| **Security** | Implemented | JWT auth, bcrypt hashing, RBAC, inactive-account enforcement, TOTP MFA, password reset, audit log, security headers, CORS config, env-based secrets, SQL parameterization (ORM). Enterprise SSO/SAML/OAuth requires an identity provider. |
| **Data privacy & compliance** | Implemented (technical) / External (legal) | Role controls, data minimization, audit logs, password reset token expiry, activation/deactivation. GDPR/FERPA/COPPA/ADA/Section 508 legal compliance requires organizational policies, DPA, consent flows, retention policy, and formal audit. |
| **Accessibility / UX** | Implemented (baseline) / External (audit) | Responsive layout, semantic structure, keyboard-usable controls, readable contrast. Full WCAG 2.1 AA requires formal audit and remediation pass. |
| **Mobile responsiveness** | Implemented | Responsive SPA layout for mobile/desktop. |
| **API/integration** | Implemented | REST JSON API (`/docs` OpenAPI) covering all modules. Webhooks/SSO/payment/video-conference/CRM/LTI connectors require external services. |
| **Analytics & reporting** | Implemented | Dashboard, admin analytics, audit logs, gradebook, CSV exports. Predictive analytics requires external data pipeline. |
| **Deployment** | Implemented | Docker Compose, nginx reverse proxy, health check, persistent DB volume, env config. CDN/load-balancing/cloud HA are infrastructure concerns. |
| **Backups/DR** | External/Operational | Persistent volume + SQLite file; schedule DB backups/snapshots in ops. |
| **Quality** | Implemented | Automated pytest suite (25 tests) covering auth, MFA, password reset, messaging, settings, audit logs, uploads, courses, assessments, engagement, certificates, admin. |

## Tech Stack

- **Backend**: FastAPI, SQLAlchemy 2.0, Pydantic v2, bcrypt (passlib), JWT (PyJWT), SQLite
- **Frontend**: Vanilla HTML5/CSS3/ES6 (no build step)
- **Deployment**: Docker Compose (FastAPI/Uvicorn + nginx reverse proxy), persistent SQLite volume

## Quick Start

### Docker (recommended)

```powershell
Copy-Item .env.example .env
# Edit .env and set a strong random SECRET_KEY:
# python -c "import secrets; print(secrets.token_urlsafe(48))"
docker compose up --build
```

- Frontend + API proxy: <http://localhost:8080>
- API docs (Swagger): <http://localhost:8000/docs>
- Health check: <http://localhost:8080/health>

The SQLite database lives in the `backend_data` Docker volume, so data survives container restarts.

### Local Development

```powershell
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Open <http://localhost:8000/> (FastAPI serves `frontend/index.html`). Set `DATABASE_URL` to use a different SQLite file.

### Tests

```powershell
cd backend
pytest -q
```

## Demo Accounts

Seeded automatically on first startup (when the user table is empty):

| Role | Email | Password |
|---|---|---|
| Admin | `admin@campusedge.com` | `admin123` |
| Instructor | `instructor@campusedge.com` | `instructor123` |
| Student | `student@campusedge.com` | `student123` |
| Parent | `parent@campusedge.com` | `parent123` |

## Configuration

| Variable | Default | Description |
|---|---|---|
| `APP_ENV` | `development` | `production` enables stricter security behavior |
| `SECRET_KEY` | ephemeral in production, dev default otherwise | JWT signing key — **set in production** |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | Bearer token lifetime |
| `DATABASE_URL` | `sqlite:///./campus_edge.db` | SQLAlchemy database URL |
| `CORS_ORIGINS` | `*` | Comma-separated allowed origins |
| `BCRYPT_ROUNDS` | `12` | Password hash cost (lower for tests only) |
| `FRONTEND_PATH` | `../frontend/index.html` | Path to the SPA served at `/` |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_TLS` | unset / `587` / `true` | Optional SMTP for password-reset and notification emails (also configurable in Admin → Platform settings) |
| `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_FROM` | unset | SMTP authentication and sender address |
| `UPLOAD_DIR` | `backend/uploads` | Local file upload storage |

## API Overview

- `/api/auth` — register, login (MFA-aware), profile, change/reset password, TOTP MFA setup/enable/disable
- `/api/courses` — catalog, instructor courses, course/lesson CRUD
- `/api/courses/categories`, `/api/courses/seed-sample` — catalog categories and staff-only sample catalog seeding
- `/api/enrollments` — enrollment, status, lesson progress
- `/api/courses/{id}/quizzes`, `/api/quizzes/{id}`, `/api/quizzes/{id}/attempt` — quizzes & attempts
- `/api/courses/{id}/assignments`, `/api/assignments/{id}/submissions`, `/api/submissions/{id}/grade` — assignments & grading
- `/api/courses/{id}/gradebook` (+ `.csv`) — student/instructor gradebook
- `/api/courses/{id}/announcements`, `/api/announcements/{id}` — announcements
- `/api/courses/{id}/discussions`, `/api/discussions/{id}` — discussions & replies
- `/api/courses/{id}/reviews` — course reviews
- `/api/certificates` — certificates, issuing, public verification
- `/api/dashboard` — personalized dashboard metrics
- `/api/admin` — users, courses, analytics, audit logs, CSV exports (admin only)
- `/api/calendar`, `/api/notifications`, `/api/parents` — events, notifications, parent/guardian links
- `/api/messages`, `/api/settings`, `/api/uploads` — direct messaging, platform settings, file uploads
- `/health`, `/api/info` — health and version info

Full interactive documentation is available at `/docs`.
