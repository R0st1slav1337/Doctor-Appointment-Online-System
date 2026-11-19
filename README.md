# Online Doctor Appointment System

Angular (frontend) + Django REST Framework (backend) + PostgreSQL.

## Requirements
Python 3.12+, Node.js 20+, Angular CLI (`npm install -g @angular/cli`), PostgreSQL, Git.

## 1. Database
1. Create an empty database `clinic` (DataGrip or `psql -U postgres -c "CREATE DATABASE clinic"`).
2. Run in `clinic`, strictly in this order (each file as a whole script):
   `database/01_schema.sql`, `database/02_functions_views.sql`, `database/03_roles.sql`, `database/04_seed.sql`.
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
  appointments are kept. Booking an inactive doctor is rejected. Patients are not notified yet.
- **Phone:** stored as `+` and digits (E.164); the country is chosen from `phone_countries` and the length is checked per country.
- **Passwords:** never stored in the clinic tables. The only copy is a salted Argon2id hash in the Django login account
  (`auth_user.password`). Login: max 5 attempts per minute per IP (429 after that, the login page shows a countdown).
  Log out deletes the token on the server. A login token is valid for 24 hours (`TOKEN_TTL_HOURS`), then the site asks to
  log in again.
- **Least privilege:** the site runs as the database role `clinic_app`: it can read and write what it needs, but cannot
  DELETE clinic data, DROP/ALTER tables or create new ones. Only `migrate` and `setup_roles` run as `postgres`.

## 2. Backend
```
cd Backend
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
Environment variables (all optional on your computer, needed on a real server):
`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`,
`DJANGO_ALLOWED_HOSTS` (comma-separated), `CORS_ALLOWED_ORIGINS` (comma-separated frontend addresses).

## 3. Frontend (second terminal)
```
cd Frontend
npm install
ng serve
```
Open http://localhost:4200 - you should see the list of doctors.

## 4. Deploy (trial, free): Render + Neon
The final defense runs on free hosting: the database on **Neon**, Django and Angular on **Render**.
Local development does not change: all settings below are environment variables with local defaults.

**Database (Neon, free plan).**
1. Create a project on neon.tech (region close to us, e.g. Frankfurt). Copy host, database (`neondb`), user and password.
2. Connect from DataGrip (SSL is required) and run `01`, `02`, `04` in order. Then `99_tests.sql` must end with `failed = 0`.
   Least privilege on Neon: first create the role `clinic_app` in the Neon dashboard (Roles; Neon generates a strong
   password - it rejects weak ones like `change_me_app`), then run `03_roles.sql` (it skips CREATE ROLE when the role
   exists). After `migrate` + `setup_roles` (step 3, as the owner) set `DB_USER=clinic_app` and its password on Render.
3. On your computer, point Django at Neon once and create the Django tables and users:
```
$env:DB_HOST="<neon host>"; $env:DB_NAME="neondb"; $env:DB_USER="<neon user>"; $env:DB_PASSWORD="<neon password>"; $env:DB_SSLMODE="require"
python manage.py migrate
python manage.py setup_roles
```
   Close this terminal afterwards so that `runserver` uses your local database again.

**Backend (Render, Web Service, free).** Root directory `Backend`, build `pip install -r requirements.txt`,
start `gunicorn config.wsgi:application`. Environment: `PYTHON_VERSION=3.12.7`, `DB_HOST`, `DB_NAME`, `DB_USER`,
`DB_PASSWORD`, `DB_SSLMODE=require`, `DJANGO_SECRET_KEY` (random), `DJANGO_DEBUG=0`,
`DJANGO_ALLOWED_HOSTS=<backend>.onrender.com`, `CORS_ALLOWED_ORIGINS=https://<frontend>.onrender.com`.

**Frontend (Render, Static Site, free).** Root directory `Frontend`, publish directory `dist/Frontend/browser`, build:
```
npm ci && sed -i "s#http://127.0.0.1:8000/api#$API_URL#" src/environments/environment.ts && npx ng build
```
Environment: `API_URL=https://<backend>.onrender.com/api`. Rewrite rule: `/*` to `/index.html` (Angular routes).

**Notes.**
- Secrets are set only in the Render and Neon dashboards, never in the repository.
- Every merge to `main` redeploys automatically, so merge only green PRs.
- The free backend sleeps after 15 minutes without requests and takes up to a minute to wake up: open the site before the demo.
- The schema changed? Recreate the Neon database (`00_reset.sql`, then the steps above).
- Demo users from `setup_roles` have a public password. For the final defense create real staff with `create_staff`.

## Task 10: who did what
- Weekly doctor schedules with lunch break and slot generation (`weekly_schedules`, `generate_slots`) - Gulsezim
- Doctor deactivation with automatic rebooking - Zhanerke
- Phone with country selection and longer appointment reason - Amina
- Automatic refresh of the doctors list and free slots (every 30 seconds) - Altynai
- Role rules, README, merge of the above into one schema - Rostislav

## Task 11: who did what
- Password storage and account security (Argon2, one place for the hash, login attempt limit, server logout,
  password change), phone country on the frontend, profile with contacts and own appointments with the reason - Amina
  (`api/throttles.py`, `services/PhoneService.ts`, `pages/me`)

## Week 12: security (Amina)
- The site runs as the limited database role `clinic_app` (`03_roles.sql`, `api/db_roles.py`, tests in `99_tests.sql`)
- Login tokens expire after 24 hours (`api/authentication.py`); the site then opens the login page with a message
- Blocked login (429) shows "try again in N s" with a countdown instead of "Failed to connect"
- Access tests `api/test_access.py`: 401/403 for every protected endpoint, and on the real schema a patient/doctor
  cannot cancel, move, confirm, read or close somebody else's appointment

## Rules
- Do not commit passwords. Use `$env:DB_PASSWORD`.
- Models use `managed = False`: the database is created by the SQL files in `database/`, not by Django.
  To change a table, change the SQL and tell the team.
- Work in a branch (`git checkout -b feature/name`) and open a Pull Request into `main`. Never push to `main` directly.
- Every Pull Request is checked by GitHub Actions (SQL tests, Django tests, Angular build). Merge only when the check is green.
- Roles of the system: see [ROLES.md](ROLES.md).
