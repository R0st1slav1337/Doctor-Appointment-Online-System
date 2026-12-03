# Online Doctor Appointment System

| | |
|---|---|
| Lecture time | Fri 09:00-12:00 |
| Group number and name | 13 Ogurchiki |
| Team number | 13 |
| Project name | Online Doctor Appointment System |
| Live site | https://online-doctor-appointment-web.onrender.com |

## Team
| Student ID | GitHub username | My contribution |
|---|---|---|
| 24B031854 | [R0st1slav1337](https://github.com/R0st1slav1337) | Team lead and integration: repository, CI, merges, deploy (Render + Neon); login and roles, patient registration, rescheduling, admin panel (appointments, patients, doctors, schedules), history search, doctor's day view |
| 24B031715 | [gulsezim12](https://github.com/gulsezim12) | Weekly doctor schedules, automatic slot generation, doctor absences, doctor dashboard with leave requests, doctor profiles and cards, more demo doctors, multi-language site (EN / RU / KZ) |
| 24B032027 | [gitAMN07](https://github.com/gitAMN07) | Security of the system: phone with country, Argon2 password hashes, login limit, token expiry, limited DB role `clinic_app`, change history of appointments, safe server settings, access tests for every endpoint, admin password reset, clear error messages, 404 page |
| 24B031732 | [zhanerke0613](https://github.com/zhanerke0613) | Doctor deactivation with automatic rebooking, patient approval of a rebooking, notifications, choosing another doctor or time, database refactoring with doctor profile fields |
| 24B031974 | [altynaiserikqyzy](https://github.com/altynaiserikqyzy) | Manager reports with doctor and date filters and a status chart, Excel export, ratings and reviews after completed visits, free-slot refresh, improvements of slot and account pages |

## What the system does
Angular (frontend) + Django REST Framework (backend) + PostgreSQL.

Patients find a doctor and book a free time online; doctors see their patients and mark visit results;
the clinic administrator manages appointments, patients, doctors and schedules; the manager sees workload reports.
The site is available in English, Russian and Kazakh (switcher in the menu). Live version: see "Deploy" below.

## Demo components (end-term status)
| Component | Status | What is done | Code |
|---|---|---|---|
| 5+ functions | Works | Registration and login with roles; book a free time; cancel / reschedule own appointment; doctor's day and visit results; leave requests; notifications; ratings; workload reports with Excel | [views.py](src/Backend/api/views.py), [doctor_dashboard.py](src/Backend/api/doctor_dashboard.py), [pages](src/Frontend/src/app/pages) |
| Multi-language | Works | English, Russian, Kazakh; switcher in the menu, the choice is remembered | [i18n](src/Frontend/src/app/i18n) |
| Search | Works | Change history: by patient (name, email, phone), doctor, specialty, appointment number, type of change and dates; patients search in the admin panel | [admin-audit](src/Frontend/src/app/pages/admin-audit), `GET /api/admin/audit/` |
| Admin panel | Works | Tabs: Appointments, Patients, Doctors (with weekly schedule), Leave requests, History | [admin-layout](src/Frontend/src/app/pages/admin-layout) |

Project documents (aim, objectives, competitors, SWOT, use-case, ER and architecture diagrams): [docs/](docs/README.md).
AI tools we used: [AI_USAGE.md](AI_USAGE.md).

## Features by role
| Role | What they can do | Pages |
|---|---|---|
| Guest | See the doctors with ratings and reviews, a doctor's professional profile, free times; register as a patient | `/`, `/doctors/:id`, `/free-slots`, `/register` |
| Patient | Book a free time with a reason for the visit; see, cancel and reschedule own appointments (same doctor); edit the reason of a future appointment; answer an automatic rebooking (approve, decline, choose another doctor or time); notifications (bell); rate a completed visit; edit own name, phone and date of birth; change the password | `/free-slots`, `/me` |
| Doctor | Today's patients with the reason, mark a visit completed or no-show; look at any other day (tomorrow first); request vacation, sick leave or a day off | `/doctor/dashboard` |
| Administrator | Admin panel with tabs: **Appointments** (book for a patient, reschedule to the same doctor or a doctor of the same specialty, cancel), **Patients** (search, edit data, reset the password), **Doctors** (add, edit card and professional information, weekly schedule with lunch, deactivate and activate), **Leave requests** (approve or reject), **History** (every change of every appointment, search by patient, doctor, specialty, type of change and dates); reports | `/admin/...`, `/reports` |
| Manager | Read-only workload reports: date and doctor filters, status chart, Excel download; no patient names or visit reasons | `/reports` |

Who may do what, in detail: [ROLES.md](ROLES.md). Every rule is checked by the server, the menu only hides links.

## Project structure
```
src/Backend/                  Django REST API
  config/                     settings (environment variables), main urls, JSON error pages
  api/views.py                patients, booking, admin panel, doctors, schedules, reports
  api/doctor_dashboard.py     doctor's day, visit results, leave requests
  api/notifications.py        patient notifications and alternative times
  api/authentication.py       token login with expiry, app.user for the history trigger
  api/roles.py                role_required: patient, doctor, admin, manager
  api/models.py               Django models of the SQL tables (managed = False)
  api/test_*.py, api/tests.py Django tests
  api/management/commands/    create_staff (admin/manager accounts), setup_roles (demo users, DB rights)
src/Frontend/src/app/         Angular (standalone components, every page except home is lazy-loaded)
  pages/                      one folder per page; admin-layout holds the admin panel tabs
  services/                   auth and route guard, HTTP error texts, server wake-up banner, phones
  i18n/                       en / ru / kk dictionaries and the translate pipe
database/                     PostgreSQL: the schema is created by these files, not by Django
  01_schema.sql               tables, constraints, indexes
  02_functions_views.sql      booking, cancel, reschedule, slot generation, triggers (deactivation, history), views
  03_roles.sql                limited database roles clinic_app (the site) and clinic_report
  06_week14_schedule.sql      rebuilding free slots after a schedule change
  07_week14_doctor_profiles.sql  doctors' professional information
  99_tests.sql                SQL tests (constraints, functions, rights)
seed/04_seed.sql              demo data: specialties, doctors, patients, schedules, slots
docs/                         aim, objectives, competitors, SWOT, use-case, ER and architecture diagrams
.github/workflows/ci.yml      checks every Pull Request: SQL tests, Django tests, Angular build
```

## Requirements
Python 3.12+, Node.js 22, Angular CLI (`npm install -g @angular/cli`), PostgreSQL, Git.

## 1. Database
1. Create an empty database `clinic` (DataGrip or `psql -U postgres -c "CREATE DATABASE clinic"`).
2. Run in `clinic`, strictly in this order (each file as a whole script):
   `database/01_schema.sql`, `database/02_functions_views.sql`, `database/03_roles.sql`, `seed/04_seed.sql`,
   `database/06_week14_schedule.sql`, `database/07_week14_doctor_profiles.sql`.
   `03_roles.sql` creates the limited role `clinic_app` that the app runs as (see "Backend"). Run it after `02`.
3. Check: run `database/99_tests.sql`. It must end with `failed = 0`. Test data is rolled back.
4. The database changed after a `git pull`? Recreate it: run `database/00_reset.sql` (deletes everything), then steps 2-3 again.

What the database does by itself:
- **Weekly schedules:** `weekly_schedules` holds one working period and an optional lunch break per doctor and weekday
  (Monday = 1 ... Sunday = 7). `generate_slots(from, to, slot_minutes)` creates `time_slots` from it; it skips lunch,
  inactive doctors and slots that already exist, so it is safe to run again.
- **Doctor deactivation:** doctors are never deleted, `is_active` is set to false. A trigger then cancels the doctor's
  future booked appointments and moves each patient to another active doctor of the same specialty (earliest slot, not
  earlier than the original one). If there is no such slot, the old booking stays cancelled. Past and completed
  appointments are kept. Booking an inactive doctor is rejected. The patient gets a notification on the site
  (bell in the menu) and can approve the new time, decline it or choose another time.
- **Phone:** stored as `+` and digits (E.164); the country is chosen from `phone_countries` and the length is checked per country.
- **Doctor reviews:** after a doctor marks an appointment completed, its patient can leave one 1–5 star rating and a written review. The home page displays the average and recent comments.
- **Passwords:** never stored in the clinic tables. The only copy is a salted Argon2id hash in the Django login account
  (`auth_user.password`). Login: max 5 attempts per minute per IP (429 after that, the login page shows a countdown).
  Log out deletes the token on the server. A login token is valid for 24 hours (`TOKEN_TTL_HOURS`), then the site asks to
  log in again.
- **Least privilege:** the site runs as the database role `clinic_app`: it can read and write what it needs, but cannot
  DELETE clinic data, DROP/ALTER tables or create new ones. Only `migrate` and `setup_roles` run as `postgres`.

## 2. Backend
```
cd src/Backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
$env:DB_PASSWORD="your_postgres_password" # replace with YOUR PostgreSQL password (the one you use in DataGrip)
python manage.py migrate        # as postgres: creates the Django tables
python manage.py setup_roles    # as postgres: demo users + rights of clinic_app on the Django tables
$env:DB_USER="clinic_app"; $env:DB_PASSWORD="change_me_app"   # the site itself runs as the limited role
python manage.py runserver
```
On Mac/Linux use `export DB_PASSWORD=...` instead of `$env:DB_PASSWORD=...`.
Without the `DB_USER` line the site still works as `postgres` - fine for a quick start, but not least privilege.
Check: http://127.0.0.1:8000/api/doctors/
Demo logins (password `Clinic12345`): `a@mail.test` (patient), `a.nurtaeva@clinic.test` (doctor), `admin@clinic.test` (admin), `manager@clinic.test` (manager). Development only.
To create a new admin or manager, run `python manage.py create_staff`.
Environment variables (all optional on your computer, needed on a real server; full list with comments: [.env.example](.env.example)):
`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`,
`DJANGO_ALLOWED_HOSTS` (comma-separated), `CORS_ALLOWED_ORIGINS` (comma-separated frontend addresses).

## 3. Frontend (second terminal)
```
cd src/Frontend
npm install
ng serve
```
Open http://localhost:4200 - you should see the list of doctors.

## Running tests
| What | How | What it checks |
|---|---|---|
| SQL tests | run `database/99_tests.sql` in `clinic` | constraints, booking/cancel/reschedule functions, slot generation, deactivation, rights of `clinic_app`, read-only history; must end with `failed = 0` |
| Django tests | `cd src/Backend`, then `python manage.py test api` | 401/403 for every endpoint (a new endpoint missing from the access lists fails), own data only, admin panel, schedules, profiles, password reset, reports, history search |
| Frontend tests | `cd src/Frontend`, then `npx ng test --watch=false` | the server wake-up interceptor |
| Everything at once | open a Pull Request | GitHub Actions creates a fresh database from the SQL files, runs the SQL and Django tests and builds Angular |

## 4. Deploy (Render + Neon)
The deploy is maintained by **24B031854**. Please do not change anything in the Render or Neon dashboards yourself.

| Part | Where | Address |
|---|---|---|
| Website (Angular) | Render, Static Site | https://online-doctor-appointment-web.onrender.com |
| API (Django + gunicorn) | Render, Web Service | https://online-doctor-appointment-bwq8.onrender.com/api/ |
| Database (PostgreSQL 17) | Neon, Frankfurt | not public, only the API connects to it |

**How it works.** The browser loads the Angular site from Render. The site calls the API, and the API reads and writes
all data (doctors, slots, appointments, users) in the Neon database. The API connects as the limited role `clinic_app`
(see "Least privilege" above): it cannot delete clinic data or change tables. All settings and passwords are
environment variables in the Render dashboard, never in the repository.

**What updates by itself and what does not.**
- Code: every merge to `main` rebuilds the website and the API on Render in 2-3 minutes. That is why we merge only green PRs.
- Database: **not** automatic. If your PR changes a file in `database/` (new table, column, status, function),
  write to 24B031854 in the PR, and he will update the Neon database.
- Also tell 24B031854 if you add a Python package to `requirements.txt`, a new environment variable in `settings.py`,
  or change how the frontend calls the API.

**Good to know.**
- Free plan: the API sleeps after 15 minutes without requests. The first request then takes up to a minute.
  Open the site a few minutes before a demo.
- The live site uses the demo logins from section 2. For the final defense they are replaced by real staff accounts.

<details>
<summary>Setup from scratch (24B031854)</summary>

**1. Neon database.** Project in Frankfurt, database `neondb`, owner `neondb_owner`. Connect from DataGrip with SSL
(mode require). Roles must be created with SQL, not in the Neon dashboard: dashboard roles become members of
`neon_superuser` and could DELETE everything. Neon also rejects weak passwords, so generate them with
`python -c "import secrets; print(secrets.token_urlsafe(24))"`:
```sql
CREATE ROLE clinic_app LOGIN PASSWORD '<strong password 1>';
CREATE ROLE clinic_report LOGIN PASSWORD '<strong password 2>';
GRANT clinic_app TO neondb_owner;   -- lets 99_tests.sql check clinic_app with SET ROLE
```
Then run `database/01`, `02`, `03`, `seed/04`, `database/06`, `07` as whole scripts (Script mode) and `99_tests.sql`: it must end with `failed = 0`.

**2. Django tables and demo users** (as the owner, from your computer, in a separate terminal):
```
$env:DB_HOST="<neon host>"; $env:DB_NAME="neondb"; $env:DB_USER="neondb_owner"; $env:DB_PASSWORD="<owner password>"; $env:DB_SSLMODE="require"
python manage.py migrate
python manage.py setup_roles
```
The warning about `api` models and `makemigrations` is expected (`managed = False`): do not run `makemigrations`.
Close the terminal afterwards so that `runserver` uses the local database again.

**3. API: Render Web Service.** Root `src/Backend`, build `pip install -r requirements.txt`,
start `gunicorn config.wsgi:application`, region Frankfurt. Environment: `PYTHON_VERSION=3.12.7`, `DB_HOST`,
`DB_NAME=neondb`, `DB_USER=clinic_app`, `DB_PASSWORD=<strong password 1>`, `DB_SSLMODE=require`,
`DJANGO_SECRET_KEY` (random), `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS=<api host>.onrender.com`,
`CORS_ALLOWED_ORIGINS=https://<website host>.onrender.com`. Render may add a suffix to the name (`-bwq8`):
use the real address.

**4. Website: Render Static Site.** Root `src/Frontend`, publish directory `dist/Frontend/browser`, build:
```
npm ci && sed -i "s#http://127.0.0.1:8000/api#$API_URL#" src/environments/environment.ts && npx ng build
```
Environment: `API_URL=https://<api host>.onrender.com/api`. Redirects/Rewrites: `/*` to `/index.html`, action Rewrite
(otherwise refreshing `/me` gives 404).

**Database changed in a PR?** Small change (e.g. new grants in `03_roles.sql`): run only the changed file on Neon.
Big change: run `00_reset.sql` on Neon (check twice that the console is on Neon!), then steps 1-2 again
without CREATE ROLE (roles stay, they are not part of the schema).

**Before the final defense:** recreate the database, replace demo users with real staff (`create_staff`),
check that `99_tests.sql` gives `failed = 0`.
</details>

## Week 10: who did what
- Weekly doctor schedules with lunch break and slot generation (`weekly_schedules`, `generate_slots`) - 24B031715
- Doctor deactivation with automatic rebooking - 24B031732
- Phone with country selection and longer appointment reason - 24B032027
- Automatic refresh of the doctors list and free slots (every 30 seconds) - 24B031974
- Role rules, README, merge of the above into one schema - 24B031854

## Week 11: who did what
- Password storage and account security (Argon2, one place for the hash, login attempt limit, server logout,
  password change), phone country on the frontend, profile with contacts and own appointments with the reason - 24B032027
  (`api/throttles.py`, `services/PhoneService.ts`, `pages/me`)

## Week 12: security (24B032027)
- The site runs as the limited database role `clinic_app` (`03_roles.sql`, `api/db_roles.py`, tests in `99_tests.sql`)
- Login tokens expire after 24 hours (`api/authentication.py`); the site then opens the login page with a message
- Blocked login (429) shows "try again in N s" with a countdown instead of "Failed to connect"
- Access tests `api/test_access.py`: 401/403 for every protected endpoint, and on the real schema a patient/doctor
  cannot cancel, move, confirm, read or close somebody else's appointment

## Week 13: who did what
- Administrator part: booking for a patient, rescheduling any appointment (same doctor or same specialty),
  editing the doctor profile, reactivating doctors, login block for deactivated doctors - 24B031854
- Change history of appointments (`appointment_audit`, admin page "History"), security settings for the real
  server (`check --deploy` clean), test that every endpoint is in the access lists, section "Security" below - 24B032027
- Public doctor profile page, new interface of the doctor cards, more doctors in the demo data - 24B031715
- Notifications for patients (bell in the menu): rebooking, cancellation, reminder the day before;
  choosing another doctor or time after a rebooking - 24B031732
- Excel download of the workload report, patient ratings and reviews of completed visits - 24B031974

## Week 14: who did what
- Admin panel split into tabs (`pages/admin-layout`): Appointments, Patients, Doctors, Leave requests, History - 24B031854
- History search: patient name, email or phone, doctor, appointment number, specialty, type of change, visit dates
  (`GET /api/admin/audit/`) - 24B031854
- Patients tab: list and search, the administrator edits name, email, phone and date of birth
  (`/api/admin/patients/<id>/`); a new email also becomes the patient's login - 24B031854
- Patient edits the reason for the visit of an own future appointment (`/api/me/appointments/reason/`),
  shown in the History as "Reason edited" - 24B031854
- Doctor dashboard: "Appointments by Day" block, tomorrow first, previous/next day (`/api/doctor/day/`) - 24B031854
- Doctor's weekly schedule on the Doctors tab (`/api/admin/doctors/<id>/schedule/`): working days, hours and lunch;
  free times from tomorrow are made again, booked appointments outside the new hours are listed for the admin
  (`database/06_week14_schedule.sql`) - 24B031854
- Doctor's professional information (experience, education, languages, biography) moved from the frontend
  to the database (`database/07_week14_doctor_profiles.sql`); the administrator edits it on the Doctors tab - 24B031854
- **Password reset by the administrator** (no email: Render's free plan blocks SMTP). Admin panel -> Patients ->
  "Reset password": the server makes a temporary password (like `Kx7m-Pq4r-Zt9w`), shows it **once** and saves only
  its Argon2 hash; all the patient's tokens are deleted (logged out everywhere). The patient logs in with it and sets
  an own password in Profile -> Change password. `POST /api/admin/patients/<id>/reset-password/` - 24B032027
- **Patient edits own profile:** name, phone with country, date of birth - the same checks as at registration,
  the phone stays unique. The email (login) is changed only by the administrator. `PATCH /api/me/profile/` - 24B032027
- **Only JSON on the real server:** with `DJANGO_DEBUG=0` the HTML "browsable API" is off (`settings.py`), and an unknown
  address or an unexpected error answers `{"detail": ...}` instead of an HTML page (`api/errors.py`). - 24B032027
- **Clear error messages:** every page uses `errorText()` (`services/http-errors.ts`): the server's text if there is one,
  otherwise a readable message for 403/404/429/500 - never "Failed to connect" or an HTML page. - 24B032027
- **"Server is waking up, please wait..."** (`services/ServerStatus.ts`): a request slower than 4 s or a failed
  connection shows a banner; GET requests are repeated every 5 s for up to a minute while Render starts.
  POST is never repeated (it could book twice). - 24B032027
- **Page 404** (`pages/not-found`) for unknown addresses instead of a silent jump to the home page. - 24B032027
- **Expired token on every page:** the login answer has `expires_at`; an expired session is cleared when the site opens,
  protected pages send to the login page with "Your session has expired", and after login the user returns to
  the page he wanted. A 401 from any request does the same. A wrong password on the login page is not mistaken for an
  expired session. - 24B032027
- Tests: `api/test_access.py` (profile edit rules, reset password flow, JSON 404), `services/ServerStatus.spec.ts`
  (`npx ng test --watch=false`) - 24B032027
- Multi-language site: English, Russian, Kazakh (`i18n/`, switcher in the menu, the choice is remembered) - 24B031715
- Reports: date and doctor filters, appointments by status, stacked bar chart, Excel with the same filters - 24B031974
- Database files merged into one schema: the `05_*` files (reviews, notifications) are now part of `01`-`03`;
  a doctor on leave is no longer chosen for automatic rebooking - 24B031732

## Security (how it works)
Every request to the API goes through the same checks, from the browser down to the database:

1. **HTTPS** (real server, `DJANGO_DEBUG=0`): http is redirected to https, HSTS tells the browser to use only https,
   cookies are https-only, the site cannot be framed. Without `DJANGO_SECRET_KEY` the server refuses to start.
   Check: `python manage.py check --deploy` -> no issues.
2. **Who are you** - `Authorization: Token ...` (`api/authentication.py`). No token or an unknown one -> 401.
   A token is valid 24 hours (`TOKEN_TTL_HOURS`); log out and password change delete it on the server.
   Login: max 5 attempts per minute per IP, then 429 with the seconds to wait.
3. **What may you do** - `role_required` (`api/roles.py`): patient, doctor, admin, manager. Wrong role -> 403.
4. **Whose data** - a patient or doctor is taken from the token, never from the request: own appointments only
   (the SQL functions also check the owner).
5. **Database role** - the site connects as `clinic_app` (`database/03_roles.sql`): read and write what it needs,
   no DELETE, no DROP/ALTER/CREATE. `migrate` and `setup_roles` run as the owner.
6. **History** - every booking, cancellation, move, confirmation and visit result is written to
   `appointment_audit` by a database trigger, with the user's email (`app.user`, set per request) or the database
   user for direct changes. The site can only read it (admin page "History"); nobody can edit or delete it.

Passwords: never in the clinic tables, only a salted Argon2id hash in `auth_user.password`.
Forgotten password: the administrator makes a temporary one (shown once, only the hash is stored, all sessions end).
Tests: `api/test_access.py` (401/403 for every endpoint - a new endpoint that is not in the lists fails the test;
foreign appointments on the real schema; token expiry; history), `api/tests.py` (passwords),
`database/99_tests.sql` (clinic_app rights, history is read-only).

## Rules
- Do not commit passwords. Use `$env:DB_PASSWORD`.
- Models use `managed = False`: the database is created by the SQL files in `database/`, not by Django.
  To change a table, change the SQL and tell the team.
- Work in a branch (`git checkout -b feature/name`) and open a Pull Request into `main`. Never push to `main` directly.
- Every Pull Request is checked by GitHub Actions (SQL tests, Django tests, Angular build). Merge only when the check is green.
- Roles of the system: see [ROLES.md](ROLES.md).
