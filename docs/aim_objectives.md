# Aim and objectives

## Problem and users
Patients of a private clinic book a visit by phone: the line is busy, the administrator writes the time by hand,
and double bookings or forgotten changes happen. The clinic administrator spends hours on calls and paper schedules,
doctors do not see who comes and why, and the manager has no numbers about the doctors' workload.
Users: **patients**, **doctors**, the **clinic administrator** and the **manager**; a **guest** (not logged in) can look at
the doctors and free times.

## Aim
To build a web system in which patients book, cancel and reschedule doctor appointments online, and the clinic manages
doctors, schedules and appointments in one place.

## Objectives
Each objective can be checked on the live site or with the tests in the repository.

1. **Online booking without calls.** A guest registers, logs in, chooses a doctor and a free time and books it with a
   reason for the visit. One time slot can be booked only once (checked by the database). Check: `/free-slots`,
   `database/99_tests.sql`.
2. **Own appointments.** A patient sees, cancels and reschedules only own future appointments, edits the reason and
   answers an automatic rebooking in notifications. Check: `/me`, `src/Backend/api/test_access.py`.
3. **Doctor's day.** A doctor sees the patients of any day with the reasons, marks a visit completed or no-show and
   requests vacation, sick leave or a day off. Check: `/doctor/dashboard`.
4. **Admin panel.** The administrator books for a patient, reschedules or cancels any appointment, manages doctors,
   weekly schedules, patients and leave requests, and searches the full change history. Check: `/admin/...`.
5. **Quality and access.** The site works in English, Russian and Kazakh; every endpoint checks the role on the server
   (401/403), and the SQL tests, Django tests and Angular build run on every Pull Request (GitHub Actions).
