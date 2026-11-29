-- Week 14 - Rostislav: professional information of a doctor is stored in the database
-- (before, it was a fixed list in the frontend, found by the doctor's name: a new or renamed doctor had no profile).
-- Run after 06_week14_schedule.sql (on an existing database: run this file once).
-- The administrator edits these fields on the Doctors tab; the public profile page shows them.

ALTER TABLE doctors
    ADD COLUMN IF NOT EXISTS experience_years smallint
        CONSTRAINT doctor_experience_range CHECK (experience_years BETWEEN 0 AND 70),
    ADD COLUMN IF NOT EXISTS education varchar(200),
    ADD COLUMN IF NOT EXISTS languages varchar(200),     -- comma-separated: 'Kazakh, Russian, English'
    ADD COLUMN IF NOT EXISTS biography varchar(2000);

-- Demo information for the seed doctors (moved from the frontend, Week 13 - Gulsezim).
-- Only empty profiles are filled, so running the file again never overwrites the administrator's changes.
UPDATE doctors d
SET experience_years = v.experience_years,
    education = v.education,
    languages = v.languages,
    biography = v.biography
FROM (VALUES
    ('a.nurtaeva@clinic.test', 12, 'Kazakh National Medical University', 'Kazakh, Russian, English',
     'Specializes in general medicine, preventive healthcare and treatment of common diseases. Provides individual consultations and helps patients maintain a healthy lifestyle.'),
    ('m.sadykov@clinic.test', 15, 'Astana Medical University', 'Kazakh, Russian',
     'Experienced cardiologist specializing in heart diseases, blood pressure management and cardiovascular health.'),
    ('d.omarova@clinic.test', 8, 'Kazakh National Medical University', 'Kazakh, Russian, English',
     'Specializes in skin diseases, acne treatment and dermatological consultations. Provides individual skincare recommendations.'),
    ('a.bekov@clinic.test', 10, 'Karaganda Medical University', 'Kazakh, Russian',
     'Provides general medical consultations, health examinations and preventive care for adult patients.'),
    ('a.tulegenova@clinic.test', 7, 'Astana Medical University', 'Kazakh, Russian, English',
     'Focuses on general healthcare, disease prevention and individual treatment plans.'),
    ('d.karimov@clinic.test', 11, 'Semey Medical University', 'Kazakh, Russian',
     'Experienced in general medicine, diagnosis and treatment of common health conditions.'),
    ('m.akhmetova@clinic.test', 13, 'Kazakh National Medical University', 'Kazakh, Russian, English',
     'Specializes in cardiovascular diseases, heart health and preventive cardiology.'),
    ('a.zhumabayev@clinic.test', 16, 'Karaganda Medical University', 'Kazakh, Russian',
     'Provides cardiovascular consultations and treatment for chronic heart conditions.'),
    ('a.iskakova@clinic.test', 9, 'Astana Medical University', 'Kazakh, Russian, English',
     'Focuses on heart disease prevention, cardiovascular examinations and individual patient care.'),
    ('k.nurgaliyeva@clinic.test', 8, 'Kazakh National Medical University', 'Kazakh, Russian, English',
     'Specializes in dermatology, skin health and treatment of common skin conditions.'),
    ('t.askarov@clinic.test', 14, 'Semey Medical University', 'Kazakh, Russian',
     'Experienced dermatologist providing consultations and treatment for various skin diseases.'),
    ('s.kim@clinic.test', 10, 'Karaganda Medical University', 'Russian, English, Korean',
     'Specializes in dermatological care, skin examinations and acne treatment.')
) AS v(email, experience_years, education, languages, biography)
WHERE d.email = v.email
  AND d.experience_years IS NULL AND d.education IS NULL AND d.languages IS NULL AND d.biography IS NULL;
