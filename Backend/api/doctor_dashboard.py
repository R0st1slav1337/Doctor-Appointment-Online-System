# Week 12 - Gulsezim
# Doctor Dashboard and Absence Management.
# Doctors see today's patients and update appointment results.
# Doctors request time off; administrators approve or reject it.

from datetime import date, timedelta

from django.db import connection, transaction, IntegrityError
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Doctors
from .roles import role_required


# Week 12 - Gulsezim
# Find the doctor using the logged-in account.
# Never trust a doctor ID supplied by the browser.
def get_current_doctor(request):
    return Doctors.objects.filter(
        email=request.user.username,
        is_active=True
    ).first()


def parse_leave_date(value):
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def fetch_rows(cursor):
    columns = [column[0] for column in cursor.description]
    return [
        dict(zip(columns, row))
        for row in cursor.fetchall()
    ]


# Week 12 - Gulsezim
# Show today's patients with appointment time and visit reason.
@api_view(['GET'])
@role_required('doctor')
def doctor_today(request):
    doctor = get_current_doctor(request)

    if doctor is None:
        return Response(
            {'detail': 'Active doctor profile not found.'},
            status=404
        )

    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT
                a.appointment_id,
                p.full_name AS patient_name,
                a.reason,
                a.status,
                t.slot_date,
                t.start_time,
                t.end_time
            FROM appointments a
            JOIN patients p
                ON p.patient_id = a.patient_id
            JOIN time_slots t
                ON t.slot_id = a.slot_id
            WHERE t.doctor_id = %s
              AND t.slot_date = clinic_today()
              AND a.status IN ('booked', 'completed', 'no_show')
            ORDER BY t.start_time, a.appointment_id
        """, [doctor.doctor_id])

        appointments = fetch_rows(cursor)

    return Response({
        'doctor_name': doctor.full_name,
        'appointments': appointments
    })

# Week 14 - Rostislav: the doctor's appointments on one day, by default TOMORROW
# (the "Today's patients" block shows only today). The page moves day by day with ?date=YYYY-MM-DD.
# Cancelled appointments are not shown. Only the logged-in doctor's own appointments.
@api_view(['GET'])
@role_required('doctor')
def doctor_day(request):
    doctor = get_current_doctor(request)
    if doctor is None:
        return Response({'detail': 'Active doctor profile not found.'}, status=404)

    raw_date = request.query_params.get('date')
    day = None
    if raw_date:
        day = parse_leave_date(raw_date)   # the same YYYY-MM-DD check as for leave dates
        if day is None:
            return Response({'detail': 'The date must be in the format YYYY-MM-DD.'}, status=400)

    with connection.cursor() as cursor:
        cursor.execute('SELECT clinic_today()')
        today = cursor.fetchone()[0]
        if day is None:
            day = today + timedelta(days=1)

        cursor.execute("""
            SELECT a.appointment_id, p.full_name AS patient_name, a.reason, a.status,
                   t.slot_date, t.start_time, t.end_time
            FROM appointments a
            JOIN patients p   ON p.patient_id = a.patient_id
            JOIN time_slots t ON t.slot_id = a.slot_id
            WHERE t.doctor_id = %s
              AND t.slot_date = %s
              AND a.status IN ('booked', 'completed', 'no_show')
            ORDER BY t.start_time, a.appointment_id
        """, [doctor.doctor_id, day])
        appointments = fetch_rows(cursor)

    return Response({'date': day, 'today': today, 'appointments': appointments})

# Week 12 - Gulsezim
# Mark an appointment as completed or no-show.
# A doctor can update only their own finished appointment.
@api_view(['POST'])
@role_required('doctor')
def doctor_mark_appointment(request):
    doctor = get_current_doctor(request)

    if doctor is None:
        return Response(
            {'detail': 'Active doctor profile not found.'},
            status=404
        )

    new_status = request.data.get('status')

    if new_status not in ('completed', 'no_show'):
        return Response(
            {'detail': 'Invalid appointment status.'},
            status=400
        )

    try:
        appointment_id = int(request.data.get('appointment_id'))

        if appointment_id <= 0:
            raise ValueError

    except (ValueError, TypeError):
        return Response(
            {'detail': 'Invalid appointment ID.'},
            status=400
        )

    with connection.cursor() as cursor:
        cursor.execute("""
            UPDATE appointments a
            SET status = %s
            FROM time_slots t
            WHERE a.slot_id = t.slot_id
              AND a.appointment_id = %s
              AND t.doctor_id = %s
              AND a.status = 'booked'
              AND (t.slot_date + t.end_time) <= clinic_now()
            RETURNING a.appointment_id
        """, [
            new_status,
            appointment_id,
            doctor.doctor_id
        ])

        updated = cursor.fetchone()

    if updated is None:
        return Response(
            {
                'detail':
                'Appointment is not yours, not booked, or not finished yet.'
            },
            status=409
        )

    return Response({
        'appointment_id': appointment_id,
        'status': new_status
    })


# Week 12 - Gulsezim
# Doctor can view leave requests or submit a new request.
@api_view(['GET', 'POST'])
@role_required('doctor')
def doctor_leave(request):
    doctor = get_current_doctor(request)

    if doctor is None:
        return Response(
            {'detail': 'Active doctor profile not found.'},
            status=404
        )

    if request.method == 'GET':
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    request_id,
                    start_date,
                    end_date,
                    reason,
                    status,
                    created_at
                FROM doctor_leave_requests
                WHERE doctor_id = %s
                ORDER BY created_at DESC, request_id DESC
            """, [doctor.doctor_id])

            requests = fetch_rows(cursor)

        return Response(requests)

    start_date = parse_leave_date(request.data.get('start_date'))
    end_date = parse_leave_date(request.data.get('end_date'))
    reason = request.data.get('reason')

    if (
        start_date is None
        or end_date is None
        or start_date < timezone.localdate()
        or end_date < start_date
        or (end_date - start_date).days > 90
    ):
        return Response(
            {'detail': 'Choose valid future dates (maximum 91 days).'},
            status=400
        )

    if reason not in ('vacation', 'sick_leave', 'day_off'):
        return Response(
            {'detail': 'Invalid leave reason.'},
            status=400
        )

    with transaction.atomic():
        # Prevent concurrent conflicting requests for this doctor.
        Doctors.objects.select_for_update().get(
            doctor_id=doctor.doctor_id
        )

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT 1
                FROM doctor_unavailability
                WHERE doctor_id = %s
                  AND daterange(start_date, end_date, '[]')
                      && daterange(%s::date, %s::date, '[]')

                UNION ALL

                SELECT 1
                FROM doctor_leave_requests
                WHERE doctor_id = %s
                  AND status IN ('pending', 'approved')
                  AND daterange(start_date, end_date, '[]')
                      && daterange(%s::date, %s::date, '[]')
                LIMIT 1
            """, [
                doctor.doctor_id,
                start_date,
                end_date,
                doctor.doctor_id,
                start_date,
                end_date
            ])

            if cursor.fetchone():
                return Response(
                    {'detail': 'These dates overlap another absence or request.'},
                    status=409
                )

            cursor.execute("""
                INSERT INTO doctor_leave_requests
                    (doctor_id, start_date, end_date, reason)
                VALUES (%s, %s, %s, %s)
                RETURNING request_id
            """, [
                doctor.doctor_id,
                start_date,
                end_date,
                reason
            ])

            request_id = cursor.fetchone()[0]

    return Response({
        'request_id': request_id,
        'status': 'pending'
    }, status=201)


# Week 12 - Gulsezim
# Administrator can view all doctors' leave requests.
@api_view(['GET'])
@role_required('admin')
def admin_leave_requests(request):
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT
                r.request_id,
                r.doctor_id,
                d.full_name AS doctor_name,
                r.start_date,
                r.end_date,
                r.reason,
                r.status,
                r.created_at
            FROM doctor_leave_requests r
            JOIN doctors d
                ON d.doctor_id = r.doctor_id
            ORDER BY
                CASE WHEN r.status = 'pending' THEN 0 ELSE 1 END,
                r.created_at DESC,
                r.request_id DESC
        """)

        requests = fetch_rows(cursor)

    return Response(requests)


# Week 12 - Gulsezim
# Administrator approves or rejects a doctor's leave request.
# Approved dates are saved in the existing doctor_unavailability table.
@api_view(['POST'])
@role_required('admin')
def admin_review_leave(request):
    try:
        request_id = int(request.data.get('request_id'))

        if request_id <= 0:
            raise ValueError

    except (ValueError, TypeError):
        return Response(
            {'detail': 'Invalid request ID.'},
            status=400
        )

    decision = request.data.get('decision')

    if decision not in ('approved', 'rejected'):
        return Response(
            {'detail': 'Choose approved or rejected.'},
            status=400
        )

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("""
                    SELECT doctor_id
                    FROM doctor_leave_requests
                    WHERE request_id = %s
                """, [request_id])

                row = cursor.fetchone()

                if row is None:
                    return Response(
                        {'detail': 'Leave request not found.'},
                        status=404
                    )

                doctor_id = row[0]

                # Use the same lock order as the doctor's request.
                cursor.execute("""
                    SELECT doctor_id FROM doctors
                    WHERE doctor_id = %s FOR UPDATE
                """, [doctor_id])

                cursor.execute("""
                    SELECT start_date, end_date, status
                    FROM doctor_leave_requests
                    WHERE request_id = %s
                    FOR UPDATE
                """, [request_id])

                start_date, end_date, current_status = cursor.fetchone()

                if current_status != 'pending':
                    return Response(
                        {'detail': 'Request already processed.'},
                        status=409
                    )

                if decision == 'approved':
                    if start_date < timezone.localdate():
                        return Response(
                            {'detail': 'Cannot approve past dates.'},
                            status=409
                        )

                    # Do not approve leave when patients are already booked.
                    cursor.execute("""
                        SELECT 1
                        FROM appointments a
                        JOIN time_slots t ON t.slot_id = a.slot_id
                        WHERE t.doctor_id = %s
                          AND t.slot_date BETWEEN %s AND %s
                          AND a.status IN ('booked', 'pending')
                        LIMIT 1
                    """, [doctor_id, start_date, end_date])

                    if cursor.fetchone():
                        return Response(
                            {
                                'detail':
                                'Existing bookings must be resolved before approval.'
                            },
                            status=409
                        )

                    cursor.execute("""
                        INSERT INTO doctor_unavailability
                            (doctor_id, start_date, end_date, reason)
                        SELECT doctor_id, start_date, end_date, reason
                        FROM doctor_leave_requests
                        WHERE request_id = %s
                    """, [request_id])

                cursor.execute("""
                    UPDATE doctor_leave_requests
                    SET status = %s
                    WHERE request_id = %s
                """, [decision, request_id])

    except IntegrityError:
        return Response(
            {'detail': 'Absence conflicts with existing dates.'},
            status=409
        )

    return Response({
        'request_id': request_id,
        'status': decision
    })

