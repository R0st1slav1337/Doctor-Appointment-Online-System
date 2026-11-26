-- Week 13 - Zhanerke. Apply once to an existing database as its owner.
BEGIN;
CREATE TABLE IF NOT EXISTS notifications (
    notification_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    patient_id integer NOT NULL REFERENCES patients(patient_id),
    appointment_id integer NOT NULL REFERENCES appointments(appointment_id),
    kind varchar(20) NOT NULL CHECK (kind IN ('rebooked','cancelled','reminder')),
    message text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    read_at timestamptz,
    UNIQUE (appointment_id, kind)
);
CREATE INDEX IF NOT EXISTS ix_notifications_patient ON notifications(patient_id, created_at DESC);
GRANT SELECT, INSERT, UPDATE ON notifications TO clinic_app;
GRANT USAGE, SELECT ON SEQUENCE notifications_notification_id_seq TO clinic_app;

CREATE OR REPLACE FUNCTION cancel_future_bookings_on_deactivation()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    old_booking record;
    replacement_slot integer;
    replacement_id integer;
BEGIN
    IF OLD.is_active AND NOT NEW.is_active THEN
        -- Preserve original appointment rows as cancelled history.
        -- Find another ACTIVE doctor with the SAME specialty, preferably
        -- on the same day and close to the original time; then later slots.
        FOR old_booking IN
            SELECT a.appointment_id, a.patient_id, a.reason, t.slot_id,
                   t.slot_date, t.start_time
            FROM appointments a
            JOIN time_slots t ON t.slot_id = a.slot_id
            WHERE t.doctor_id = NEW.doctor_id
              AND a.status IN ('booked', 'pending')
              AND (t.slot_date + t.start_time) > clinic_now()
            ORDER BY t.slot_date, t.start_time, a.appointment_id
            FOR UPDATE OF a
        LOOP
            replacement_slot := NULL;
            SELECT candidate.slot_id INTO replacement_slot
            FROM time_slots candidate
            JOIN doctors other_doctor ON other_doctor.doctor_id = candidate.doctor_id
            JOIN specialties sp ON sp.specialty_id = other_doctor.specialty_id
            WHERE other_doctor.doctor_id <> NEW.doctor_id
              AND other_doctor.is_active
              AND sp.is_active
              AND NOT EXISTS (SELECT 1 FROM doctor_unavailability u WHERE u.doctor_id = candidate.doctor_id AND candidate.slot_date BETWEEN u.start_date AND u.end_date)
              AND other_doctor.specialty_id = NEW.specialty_id
              AND (candidate.slot_date + candidate.start_time) > clinic_now()
              AND (candidate.slot_date + candidate.start_time) >=
                  (old_booking.slot_date + old_booking.start_time)
              AND NOT EXISTS (
                  SELECT 1 FROM appointments existing
                  WHERE existing.slot_id = candidate.slot_id
                    AND existing.status <> 'cancelled'
              )
            ORDER BY candidate.slot_date,
                     CASE WHEN candidate.slot_date = old_booking.slot_date THEN 0 ELSE 1 END,
                     ABS(EXTRACT(EPOCH FROM (candidate.start_time - old_booking.start_time))),
                     candidate.start_time, candidate.slot_id
            LIMIT 1
            FOR UPDATE OF candidate SKIP LOCKED;

            UPDATE appointments SET status = 'cancelled',
                rebooking_status = CASE WHEN rebooking_status = 'pending' THEN 'declined' ELSE rebooking_status END
            WHERE appointment_id = old_booking.appointment_id;

            IF replacement_slot IS NOT NULL THEN
                -- Insert in the same transaction: failure rolls back deactivation.
                INSERT INTO appointments (patient_id, slot_id, status, reason, rebooking_status)
                VALUES (old_booking.patient_id, replacement_slot, 'pending', old_booking.reason, 'pending')
                RETURNING appointment_id INTO replacement_id;
                INSERT INTO notifications(patient_id, appointment_id, kind, message)
                VALUES (old_booking.patient_id, replacement_id, 'rebooked',
                        'Your appointment was moved to another doctor. Please confirm or choose another time.');
            ELSE
                INSERT INTO notifications(patient_id, appointment_id, kind, message)
                VALUES (old_booking.patient_id, old_booking.appointment_id, 'cancelled',
                        'Your appointment was cancelled because your doctor is unavailable. Please book another appointment.');
            END IF;
            -- No suitable slot: old booking remains cancelled, no invented replacement.
        END LOOP;
    END IF;
    RETURN NEW;
END $$;


-- Generate tomorrow's reminders when a patient opens the site; unique key prevents duplicates.
CREATE OR REPLACE FUNCTION generate_patient_reminders(p_patient_id integer)
RETURNS void LANGUAGE sql AS $$
    INSERT INTO notifications(patient_id, appointment_id, kind, message)
    SELECT a.patient_id, a.appointment_id, 'reminder',
           'Tomorrow you have an appointment with ' || d.full_name || ' on ' || to_char(t.slot_date, 'DD.MM.YYYY') || ' at ' || to_char(t.start_time, 'HH24:MI') || '.'
    FROM appointments a JOIN time_slots t ON t.slot_id = a.slot_id
    JOIN doctors d ON d.doctor_id = t.doctor_id
    WHERE a.patient_id = p_patient_id AND a.status = 'booked'
      AND t.slot_date = clinic_today() + 1
    ON CONFLICT (appointment_id, kind) DO NOTHING;
$$;
COMMIT;
