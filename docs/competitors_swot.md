# Competitor analysis and SWOT

## Competitors (Kazakhstan)

| Competitor | What they do well | Weak points | How we are different |
|---|---|---|---|
| **Damumed** (state medical information system, app and web) | Booking and home doctor visits in state polyclinics, medical records, test results and medicine search in one app; used all over Kazakhstan | Made for state polyclinics a person is attached to; many services in one app, so simple booking is not the main focus; a private clinic cannot adapt it to its own rules | A system for one private clinic: its own doctors, schedules with lunch breaks, leave requests, admin panel and manager reports |
| **DOQ.kz** (doctor search and booking service) | Shows free time slots of doctors in many clinics, real patient reviews, simple online booking | An aggregator: the clinic pays a commission for each patient and does not own the system or the data; works only in several big cities | No commission; the clinic owns the system and the database; patients also get automatic rebooking when a doctor is deactivated |
| **iDoctor.kz** (doctor catalog, Chocofamily) | Large catalog of doctors and clinics in Kazakhstan, filters by price, place and experience | Booking often goes through an operator call; it is a catalog, not a tool for the clinic's daily work | Booking is fully online and is written to the database at once; doctors and administrators work in the same system |

## SWOT

| Strengths | Weaknesses |
|---|---|
| Full cycle from booking to the visit result (completed / no-show) and a rating | Free hosting (Render): the API sleeps after 15 minutes, the first request can take up to a minute |
| Rules are checked in the database: no double booking, no overlapping slots or leaves | Notifications only on the site (bell); no email or SMS yet |
| Security: roles checked on the server, Argon2 password hashes, limited DB role `clinic_app`, read-only change history | No mobile app and no online payment |
| Three languages (EN / RU / KZ); automatic tests and CI on every Pull Request | Built for one clinic; several clinics would need changes in the data model |

| Opportunities | Threats |
|---|---|
| Private clinics want online booking and fewer phone calls | Strong existing players: Damumed (state), DOQ.kz, iDoctor.kz |
| Add SMS / WhatsApp reminders and email password reset | Medical and personal data must be protected by law; a data leak would damage trust |
| Add online consultations and payments | Free hosting limits (sleeping server, database size) |
| Support several clinics (branches) in one system | Users already used to other apps may not want a new account |
