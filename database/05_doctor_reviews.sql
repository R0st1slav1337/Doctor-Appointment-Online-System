-- Patient ratings and written feedback for completed appointments.
-- Run after 04_seed.sql on the current schema.
CREATE TABLE IF NOT EXISTS doctor_reviews (
    review_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    appointment_id integer NOT NULL UNIQUE REFERENCES appointments(appointment_id),
    patient_id integer NOT NULL REFERENCES patients(patient_id),
    doctor_id integer NOT NULL REFERENCES doctors(doctor_id),
    rating smallint NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment varchar(1000) NOT NULL CHECK (char_length(trim(comment)) > 0),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_doctor_reviews_doctor ON doctor_reviews(doctor_id);
GRANT SELECT, INSERT ON doctor_reviews TO clinic_app;
GRANT USAGE, SELECT ON SEQUENCE doctor_reviews_review_id_seq TO clinic_app;
