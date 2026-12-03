-- Week 14 - Rostislav: the administrator changes a doctor's weekly schedule.
-- Run after 04_seed.sql (on an existing database: run this file once).
--
-- After a new schedule is saved, the doctor's FUTURE FREE slots (from tomorrow, never booked) are removed
-- and generated again from the new schedule. Slots that have an appointment (booked, completed or cancelled)
-- are never touched: a booked appointment stays where it is, and the site shows the administrator which
-- booked appointments are outside the new working hours, so they can be moved.
-- The site role clinic_app has no DELETE right, so the removal is done by a SECURITY DEFINER function
-- (it runs with the rights of its owner), and it can remove only free future slots of one doctor.

-- true = the slot is inside the doctor's active working hours of that weekday and not in the lunch break
CREATE OR REPLACE FUNCTION slot_fits_schedule(p_doctor_id integer, p_date date, p_start time, p_end time)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1
        FROM weekly_schedules ws
        WHERE ws.doctor_id = p_doctor_id
          AND ws.is_active
          AND ws.day_of_week = EXTRACT(ISODOW FROM p_date)
          AND p_start >= ws.start_time
          AND p_end <= ws.end_time
          AND (ws.lunch_start IS NULL OR p_end <= ws.lunch_start OR p_start >= ws.lunch_end)
    )
$$;

-- Returns the number of removed free slots.
CREATE OR REPLACE FUNCTION apply_doctor_schedule(p_doctor_id integer, p_days_ahead integer, p_slot_minutes integer)
RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_removed integer;
BEGIN
    DELETE FROM time_slots t
    WHERE t.doctor_id = p_doctor_id
      AND t.slot_date > clinic_today()
      AND NOT EXISTS (SELECT 1 FROM appointments a WHERE a.slot_id = t.slot_id);
    GET DIAGNOSTICS v_removed = ROW_COUNT;

    -- new slots from the new schedule; a slot that overlaps a kept (booked) slot is skipped
    PERFORM generate_slots(clinic_today() + 1, clinic_today() + p_days_ahead, p_slot_minutes);
    RETURN v_removed;
END $$;

-- only the site may call it (and the owner)
REVOKE ALL ON FUNCTION apply_doctor_schedule(integer, integer, integer) FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'clinic_app') THEN
        GRANT EXECUTE ON FUNCTION apply_doctor_schedule(integer, integer, integer) TO clinic_app;
    END IF;
END $$;
