-- Week 12 upgrade for an EXISTING database (run once after 01_schema and 02_functions_views).
-- Do not reset your database: existing patients and appointments are preserved.
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS rebooking_status varchar(15);
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'appointments_rebooking_status_check') THEN
        ALTER TABLE appointments ADD CONSTRAINT appointments_rebooking_status_check
            CHECK (rebooking_status IN ('pending', 'approved', 'declined'));
    END IF;
END $$;

-- Replace trigger function with the Week 12 version, retaining the same trigger.
CREATE OR REPLACE FUNCTION cancel_future_bookings_on_deactivation()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE old_booking record; replacement_slot integer;
BEGIN
    IF OLD.is_active AND NOT NEW.is_active THEN
        FOR old_booking IN
            SELECT a.appointment_id, a.patient_id, a.reason, t.slot_date, t.start_time
            FROM appointments a JOIN time_slots t ON t.slot_id = a.slot_id
            WHERE t.doctor_id = NEW.doctor_id AND a.status IN ('booked', 'pending')
              AND (t.slot_date + t.start_time) > clinic_now()
            ORDER BY t.slot_date, t.start_time, a.appointment_id
            FOR UPDATE OF a
        LOOP
            replacement_slot := NULL;
            SELECT candidate.slot_id INTO replacement_slot
            FROM time_slots candidate
            JOIN doctors other_doctor ON other_doctor.doctor_id = candidate.doctor_id
            JOIN specialties sp ON sp.specialty_id = other_doctor.specialty_id
            WHERE other_doctor.doctor_id <> NEW.doctor_id AND other_doctor.is_active
              AND sp.is_active AND other_doctor.specialty_id = NEW.specialty_id
              AND (candidate.slot_date + candidate.start_time) > clinic_now()
              AND (candidate.slot_date + candidate.start_time) >= (old_booking.slot_date + old_booking.start_time)
              AND NOT EXISTS (SELECT 1 FROM appointments existing
                              WHERE existing.slot_id = candidate.slot_id AND existing.status <> 'cancelled')
            ORDER BY candidate.slot_date,
                     ABS(EXTRACT(EPOCH FROM (candidate.start_time - old_booking.start_time))),
                     candidate.start_time, candidate.slot_id
            LIMIT 1 FOR UPDATE OF candidate SKIP LOCKED;
            UPDATE appointments SET status = 'cancelled',
                rebooking_status = CASE WHEN rebooking_status = 'pending' THEN 'declined' ELSE rebooking_status END
            WHERE appointment_id = old_booking.appointment_id;
            IF replacement_slot IS NOT NULL THEN
                INSERT INTO appointments (patient_id, slot_id, status, reason, rebooking_status)
                VALUES (old_booking.patient_id, replacement_slot, 'pending', old_booking.reason, 'pending');
            END IF;
        END LOOP;
    END IF;
    RETURN NEW;
END $$;
