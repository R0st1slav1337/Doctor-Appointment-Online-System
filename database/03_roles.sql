
-- Database roles (least privilege). Change the passwords before real use!
-- Week 12 - Amina: the Django app RUNS as clinic_app (DB_USER=clinic_app), not as the superuser postgres.
--   clinic_app can read and write what the site needs, but cannot DELETE clinic data, DROP or ALTER tables.
--   Even if someone found an SQL injection or stole the app's password, they could not wipe the database.
--   "migrate" and "setup_roles" still run as postgres (they create tables); setup_roles then gives clinic_app
--   the rights on the Django tables (logins, tokens) - see Backend/api/db_roles.py.
-- Run order: 01, 02, 03, 04, then python manage.py migrate + setup_roles. If you re-run this file later,
-- run "python manage.py setup_roles" again (the REVOKE below also removes the rights on the Django tables).
-- Neon: create the role clinic_app in the Neon dashboard (it generates a strong password), then run this file;
-- the CREATE ROLE below is skipped because the role already exists.
-- clinic_report is for analysts / managers (read-only, no personal data).
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'clinic_app') THEN
        CREATE ROLE clinic_app LOGIN PASSWORD 'change_me_app';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'clinic_report') THEN
        CREATE ROLE clinic_report LOGIN PASSWORD 'change_me_report';
    END IF;
END $$;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM clinic_app, clinic_report;
GRANT USAGE ON SCHEMA public, extensions TO clinic_app, clinic_report;

-- Week 12 - Gulsezim
-- Allow the application to manage doctor leave requests.
-- Application: read and write what it needs, but no DELETE and no schema changes.
GRANT SELECT, INSERT, UPDATE ON patients, doctors, specialties, time_slots, appointments, weekly_schedules, doctor_unavailability, doctor_leave_requests TO clinic_app;
DO $$
BEGIN
    IF to_regclass('public.doctor_reviews') IS NOT NULL THEN
        EXECUTE 'GRANT SELECT, INSERT ON doctor_reviews TO clinic_app';
    END IF;
END $$;

GRANT SELECT ON v_free_slots, v_doctor_load TO clinic_app;
GRANT SELECT ON phone_countries TO clinic_app, clinic_report;

GRANT EXECUTE ON FUNCTION book_appointment(integer, integer, varchar),
                          cancel_appointment(integer, integer),
                          reschedule_appointment(integer, integer, integer),
                          generate_slots(date, date, integer) TO clinic_app;

-- Reporting: read-only, without personal contacts and without the health 'reason' text.
GRANT SELECT ON specialties, doctors, time_slots, weekly_schedules TO clinic_report;
GRANT SELECT (patient_id, created_at) ON patients TO clinic_report;
GRANT SELECT (appointment_id, patient_id, slot_id, status, created_at) ON appointments TO clinic_report;
GRANT SELECT ON v_doctor_load TO clinic_report;

-- Week 12 - Gulsezim
-- Allow inserting leave requests with the identity column.
GRANT USAGE, SELECT ON SEQUENCE doctor_leave_requests_request_id_seq TO clinic_app;

-- Week 12 - Amina: every table has an IDENTITY id, and an INSERT needs USAGE on its sequence
-- (registration -> patients, booking -> appointments, new doctor -> doctors and weekly_schedules,
-- generate_slots -> time_slots, doctor absence -> doctor_unavailability). Without this the INSERT fails.
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO clinic_app;

-- Week 12 - Amina: say it explicitly - the app never deletes clinic data (cancel = status 'cancelled',
-- doctors are deactivated, not deleted) and never changes the schema.
REVOKE DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM clinic_app;
-- 00_reset.sql gives everybody CREATE in the schema; the app and the reports must not create their own tables.
REVOKE CREATE ON SCHEMA public FROM PUBLIC, clinic_app, clinic_report;

-- Week 13: preserve notification permissions if roles are reapplied.
DO $$ BEGIN
    IF to_regclass('public.notifications') IS NOT NULL THEN
        GRANT SELECT, INSERT, UPDATE ON notifications TO clinic_app;
    END IF;
END $$;

-- Week 13 - Amina: change history. The site can only READ it (admin page). Rows are written by the database
-- trigger (SECURITY DEFINER), so the site cannot add fake rows, change or delete history.
REVOKE ALL ON appointment_audit FROM clinic_app;
GRANT SELECT ON appointment_audit, v_appointment_history TO clinic_app;
