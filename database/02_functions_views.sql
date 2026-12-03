
-- Business logic that the application calls. Keeps multi-step rules inside ONE transaction.
-- Note on transactions: a PostgreSQL function runs inside the caller's transaction and cannot
-- contain COMMIT/ROLLBACK itself. If the function finishes, the caller's COMMIT saves everything;
-- if any statement raises an error, everything the function did is rolled back automatically.

-- The clinic works in Almaty time. Django connects to PostgreSQL with time zone UTC (USE_TZ = True),
-- so now() and CURRENT_DATE would give UTC time there. Every "is it in the past" check uses these two instead.
CREATE OR REPLACE FUNCTION clinic_now() RETURNS timestamp LANGUAGE sql STABLE AS
$$ SELECT now() AT TIME ZONE 'Asia/Almaty' $$;

CREATE OR REPLACE FUNCTION clinic_today() RETURNS date LANGUAGE sql STABLE AS
$$ SELECT clinic_now()::date $$;

-- Free slots: future slots of active doctors that have no active appointment.
CREATE OR REPLACE VIEW v_free_slots AS
SELECT t.slot_id, t.doctor_id, d.full_name AS doctor_name, s.specialty_id, s.name AS specialty,
       d.consultation_fee_kzt, t.slot_date, t.start_time, t.end_time
FROM time_slots t
JOIN doctors d     ON d.doctor_id = t.doctor_id AND d.is_active
JOIN specialties s ON s.specialty_id = d.specialty_id AND s.is_active

WHERE (t.slot_date + t.start_time) > clinic_now()
  AND NOT EXISTS (
      SELECT 1
      FROM appointments a
      WHERE a.slot_id = t.slot_id
            AND a.status <> 'cancelled'
  )
  AND NOT EXISTS (
      SELECT 1
      FROM doctor_unavailability du
      WHERE du.doctor_id = t.doctor_id
        AND t.slot_date BETWEEN du.start_date AND du.end_date
  );


-- Doctor load: active bookings per doctor per day (for the manager's decision).
CREATE OR REPLACE VIEW v_doctor_load AS
SELECT d.doctor_id, d.full_name AS doctor_name, t.slot_date,
       count(*) FILTER (WHERE a.status = 'booked') AS booked_appointments,
       count(DISTINCT t.slot_id)                   AS total_slots
FROM doctors d
JOIN time_slots t ON t.doctor_id = d.doctor_id
LEFT JOIN appointments a ON a.slot_id = t.slot_id
GROUP BY d.doctor_id, d.full_name, t.slot_date;

-- Book a slot. Raises a clear error if the slot is missing, the doctor is inactive,
-- the slot is in the past, or it is already taken.
-- Row lock on doctors serializes booking with deactivation.
CREATE OR REPLACE FUNCTION book_appointment(p_patient_id integer, p_slot_id integer, p_reason varchar DEFAULT NULL)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    v_start timestamp;
    v_doctor_id integer;
    v_active boolean;
    v_id integer;
BEGIN
    SELECT doctor_id INTO v_doctor_id FROM time_slots WHERE slot_id = p_slot_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Slot % does not exist', p_slot_id USING ERRCODE = 'P0002';
    END IF;
    SELECT is_active INTO v_active FROM doctors WHERE doctor_id = v_doctor_id FOR UPDATE;
    IF NOT v_active THEN
        RAISE EXCEPTION 'Doctor % is inactive', v_doctor_id USING ERRCODE = 'P0001';
    END IF;
    SELECT slot_date + start_time INTO v_start FROM time_slots WHERE slot_id = p_slot_id FOR UPDATE;
    IF v_start <= clinic_now() THEN
        RAISE EXCEPTION 'Slot % is in the past', p_slot_id USING ERRCODE = 'P0001';
    END IF;
    -- Task 11 - Gulsezim: reject booking during doctor absence
    IF EXISTS (
        SELECT 1
        FROM time_slots t
        JOIN doctor_unavailability du ON du.doctor_id = t.doctor_id
        WHERE t.slot_id = p_slot_id
        AND t.slot_date BETWEEN du.start_date AND du.end_date
    ) THEN
        RAISE EXCEPTION 'Doctor is unavailable on this date'
            USING ERRCODE = 'P0001';
    END IF;
    IF EXISTS (SELECT 1 FROM appointments WHERE slot_id = p_slot_id AND status <> 'cancelled') THEN
        RAISE EXCEPTION 'Slot % is already taken', p_slot_id USING ERRCODE = '23505';
    END IF;
    INSERT INTO appointments(patient_id, slot_id, reason)
    VALUES (p_patient_id, p_slot_id, p_reason)
    RETURNING appointment_id INTO v_id;
    RETURN v_id;
END $$;

-- Cancel an appointment (only the owner patient can cancel a booked one).
-- Week 14 - Rostislav: only a FUTURE booked appointment can be cancelled (or moved: reschedule_appointment
-- calls this function). A visit that has already started stays for the doctor to mark completed or no-show.
CREATE OR REPLACE FUNCTION cancel_appointment(p_appointment_id integer, p_patient_id integer)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    UPDATE appointments a SET status = 'cancelled'
    FROM time_slots t
    WHERE a.appointment_id = p_appointment_id AND a.patient_id = p_patient_id AND a.status = 'booked'
      AND t.slot_id = a.slot_id AND t.slot_date + t.start_time > clinic_now();
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Future booked appointment % of patient % not found', p_appointment_id, p_patient_id
              USING ERRCODE = 'P0002';
    END IF;
END $$;

-- Reschedule = cancel old + book new, all or nothing.
-- If the new slot is taken, the whole function fails and the old appointment stays booked.
CREATE OR REPLACE FUNCTION reschedule_appointment(p_appointment_id integer, p_patient_id integer, p_new_slot_id integer)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    v_reason varchar;
BEGIN
    SELECT reason INTO v_reason FROM appointments
    WHERE appointment_id = p_appointment_id AND patient_id = p_patient_id AND status = 'booked' FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Booked appointment % of patient % not found', p_appointment_id, p_patient_id
              USING ERRCODE = 'P0002';
    END IF;
    PERFORM cancel_appointment(p_appointment_id, p_patient_id);      -- step 1
    RETURN book_appointment(p_patient_id, p_new_slot_id, v_reason);   -- step 2 (error here undoes step 1)
END $$;

-- Task 10 - Gulsezim
-- Generate appointment slots from weekly doctor schedules.
CREATE OR REPLACE FUNCTION generate_slots(
    p_start_date date,
    p_end_date date,
    p_slot_minutes integer DEFAULT 30
)
RETURNS integer
LANGUAGE plpgsql
AS $$
DECLARE
    v_schedule record;
    v_date date;
    v_start timestamp;
    v_end timestamp;
    v_lunch_start timestamp;
    v_lunch_end timestamp;
    v_created integer := 0;
    v_inserted integer;
BEGIN
    IF p_start_date IS NULL OR p_end_date IS NULL
       OR p_end_date < p_start_date THEN
        RAISE EXCEPTION 'Invalid date range';
    END IF;

    IF p_slot_minutes IS NULL OR p_slot_minutes <= 0 THEN
        RAISE EXCEPTION 'Slot duration must be positive';
    END IF;

    FOR v_schedule IN
        SELECT ws.*
        FROM weekly_schedules ws
        JOIN doctors d ON d.doctor_id = ws.doctor_id
        WHERE ws.is_active = true
          AND d.is_active = true
    LOOP
        FOR v_date IN
            SELECT generate_series(
                p_start_date::timestamp,
                p_end_date::timestamp,
                interval '1 day'
            )::date
        LOOP

            -- Task 11 - Gulsezim
            -- Skip vacation, sick leave, and days off.
            IF EXTRACT(ISODOW FROM v_date) = v_schedule.day_of_week
               AND NOT EXISTS (
                   SELECT 1
                   FROM doctor_unavailability du
                   WHERE du.doctor_id = v_schedule.doctor_id
                     AND v_date BETWEEN du.start_date AND du.end_date
               )
            THEN

                v_start := v_date + v_schedule.start_time;
                v_end := v_date + v_schedule.end_time;

                IF v_schedule.lunch_start IS NOT NULL THEN
                    v_lunch_start := v_date + v_schedule.lunch_start;
                    v_lunch_end := v_date + v_schedule.lunch_end;
                ELSE
                    v_lunch_start := NULL;
                    v_lunch_end := NULL;
                END IF;

                WHILE v_start + make_interval(mins => p_slot_minutes) <= v_end LOOP

                    IF v_lunch_start IS NULL
                       OR (
                           v_start + make_interval(mins => p_slot_minutes) <= v_lunch_start
                           OR v_start >= v_lunch_end
                       )
                    THEN
                        INSERT INTO time_slots (
                            doctor_id,
                            slot_date,
                            start_time,
                            end_time
                        )
                        VALUES (
                            v_schedule.doctor_id,
                            v_date,
                            v_start::time,
                            (v_start + make_interval(mins => p_slot_minutes))::time
                        )
                        ON CONFLICT DO NOTHING;

                        GET DIAGNOSTICS v_inserted = ROW_COUNT;
                        v_created := v_created + v_inserted;
                    END IF;

                    v_start := v_start + make_interval(mins => p_slot_minutes);

                END LOOP;
            END IF;
        END LOOP;
    END LOOP;

    RETURN v_created;
END;
$$;

-- Task 10 - Amina:
-- Phone check: the number must start with '+<dial_code>' of the selected country
-- and the national part must have the right length for that country.
-- The frontend sends phone already normalized: '+' and digits only (+77011234567).
CREATE OR REPLACE FUNCTION check_patient_phone()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    c        phone_countries%ROWTYPE;
    national text;
BEGIN
    SELECT * INTO c FROM phone_countries WHERE country_code = NEW.phone_country;
    IF NOT FOUND OR NOT c.is_active THEN
        RAISE EXCEPTION 'Country % is not available for phone numbers', NEW.phone_country
              USING ERRCODE = '23514';
    END IF;

    IF NEW.phone NOT LIKE '+' || c.dial_code || '%' THEN
        RAISE EXCEPTION 'Phone number % must start with +% (%)', NEW.phone, c.dial_code, c.name
              USING ERRCODE = '23514';
    END IF;

    national := substr(NEW.phone, length(c.dial_code) + 2);
    IF length(national) NOT BETWEEN c.min_digits AND c.max_digits THEN
        RAISE EXCEPTION 'For country % the number without the code must contain between % and % digits, got %',
              c.name, c.min_digits, c.max_digits, length(national)
              USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_patients_phone ON patients;
CREATE TRIGGER trg_patients_phone
    BEFORE INSERT OR UPDATE OF phone, phone_country ON patients
    FOR EACH ROW EXECUTE FUNCTION check_patient_phone();

-- Task 10 - Zhanerke:
-- Deactivating a doctor (is_active true -> false): future booked appointments are cancelled
-- and each patient is moved to another ACTIVE doctor of the SAME specialty (earliest slot,
-- not earlier than the original). No suitable slot: the old booking stays cancelled.
-- Past and completed appointments are kept.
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


DROP TRIGGER IF EXISTS trg_cancel_future_bookings_on_deactivation ON doctors;
CREATE TRIGGER trg_cancel_future_bookings_on_deactivation
AFTER UPDATE OF is_active ON doctors
FOR EACH ROW EXECUTE FUNCTION cancel_future_bookings_on_deactivation();

-- Week 13 - Amina: appointment change history (audit log).
-- SECURITY DEFINER: the function runs with the rights of its owner (postgres), so the trigger can write to
-- appointment_audit although the site role clinic_app has no INSERT on it. The site cannot write fake rows
-- or hide changes - only the database itself writes the history. search_path is fixed for safety.
-- "Who" = app.user, set by Django for each logged-in request (Backend/api/authentication.py);
-- if empty (DataGrip, scripts), the database user is written.
CREATE OR REPLACE FUNCTION log_appointment_change()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    who    varchar(150) := COALESCE(NULLIF(current_setting('app.user', true), ''), session_user);
    action varchar(20);
BEGIN
    IF TG_OP = 'INSERT' THEN
        action := 'created';
    ELSIF NEW.status IS DISTINCT FROM OLD.status THEN
        action := 'status_changed';
    ELSIF NEW.slot_id IS DISTINCT FROM OLD.slot_id THEN
        action := 'slot_changed';
    ELSIF NEW.rebooking_status IS DISTINCT FROM OLD.rebooking_status THEN
        action := 'rebooking_changed';
    ELSIF NEW.reason IS DISTINCT FROM OLD.reason THEN
        action := 'reason_changed';
    ELSE
        RETURN NULL;   -- nothing important changed
    END IF;

    INSERT INTO appointment_audit(appointment_id, action, old_status, new_status, old_slot_id, new_slot_id,
                                  old_rebooking, new_rebooking, changed_by, db_user)
    VALUES (NEW.appointment_id, action,
            CASE WHEN TG_OP = 'UPDATE' THEN OLD.status END, NEW.status,
            CASE WHEN TG_OP = 'UPDATE' THEN OLD.slot_id END, NEW.slot_id,
            CASE WHEN TG_OP = 'UPDATE' THEN OLD.rebooking_status END, NEW.rebooking_status,
            who, session_user);
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS trg_appointments_audit ON appointments;
CREATE TRIGGER trg_appointments_audit
    AFTER INSERT OR UPDATE ON appointments
    FOR EACH ROW EXECUTE FUNCTION log_appointment_change();

-- The history cannot be edited or deleted - by anybody, the owner included.
CREATE OR REPLACE FUNCTION forbid_audit_change()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'appointment_audit is read-only: the change history cannot be edited or deleted'
          USING ERRCODE = '42501';
END $$;

DROP TRIGGER IF EXISTS trg_appointment_audit_readonly ON appointment_audit;
CREATE TRIGGER trg_appointment_audit_readonly
    BEFORE UPDATE OR DELETE ON appointment_audit
    FOR EACH ROW EXECUTE FUNCTION forbid_audit_change();

-- Readable history for the admin page: who, when, what, with the doctor and the time of the slot.
CREATE OR REPLACE VIEW v_appointment_history AS
SELECT h.audit_id, h.appointment_id, h.action, h.old_status, h.new_status,
       h.old_rebooking, h.new_rebooking, h.changed_by, h.db_user, h.changed_at,
       p.full_name AS patient_name,
       d.full_name AS doctor_name,
       t.slot_date, t.start_time,
       ot.slot_date AS old_slot_date, ot.start_time AS old_start_time
FROM appointment_audit h
JOIN appointments a      ON a.appointment_id = h.appointment_id
JOIN patients p          ON p.patient_id = a.patient_id
JOIN time_slots t        ON t.slot_id = h.new_slot_id
JOIN doctors d           ON d.doctor_id = t.doctor_id
LEFT JOIN time_slots ot  ON ot.slot_id = h.old_slot_id AND h.old_slot_id <> h.new_slot_id;   -- only if the time changed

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
