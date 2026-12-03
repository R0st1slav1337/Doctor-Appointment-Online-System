from django.db import connection, transaction, DatabaseError
from rest_framework.decorators import api_view
from rest_framework.response import Response
from .roles import role_required
from .models import Patients


@api_view(['GET'])
@role_required('patient')
def my_notifications(request):
    patient = Patients.objects.filter(email=request.user.username).first()
    if patient is None:
        return Response({'detail': 'Patient profile not found.'}, status=404)
    with connection.cursor() as cursor:
        cursor.execute('SELECT generate_patient_reminders(%s)', [patient.patient_id])
        # Week 14 - Rostislav: a reminder of a cancelled or moved appointment is not shown any more
        cursor.execute('''SELECT n.notification_id, n.appointment_id, n.kind, n.message, n.created_at, n.read_at
                          FROM notifications n
                          JOIN appointments a ON a.appointment_id = n.appointment_id
                          WHERE n.patient_id = %s
                            AND NOT (n.kind = 'reminder' AND a.status <> 'booked')
                          ORDER BY n.created_at DESC, n.notification_id DESC''', [patient.patient_id])
        columns = [c[0] for c in cursor.description]
        return Response([dict(zip(columns, row)) for row in cursor.fetchall()])


@api_view(['POST'])
@role_required('patient')
def read_notification(request, notification_id):
    with connection.cursor() as cursor:
        cursor.execute('''UPDATE notifications n SET read_at = COALESCE(n.read_at, now())
                          FROM patients p WHERE p.patient_id = n.patient_id
                          AND p.email = %s AND n.notification_id = %s
                          RETURNING n.notification_id''', [request.user.username, notification_id])
        if cursor.fetchone() is None:
            return Response({'detail': 'Notification not found.'}, status=404)
    return Response({'detail': 'Marked as read.'})


@api_view(['POST'])
@role_required('patient')
def choose_alternative(request):
    try:
        appointment_id = int(request.data.get('appointment_id'))
        slot_id = int(request.data.get('new_slot_id'))
        if min(appointment_id, slot_id) <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return Response({'detail': 'Choose a valid appointment and time.'}, status=400)
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute('''SELECT a.patient_id, a.reason, d.specialty_id, a.slot_id
                              FROM appointments a JOIN patients p ON p.patient_id = a.patient_id
                              JOIN time_slots t ON t.slot_id = a.slot_id
                              JOIN doctors d ON d.doctor_id = t.doctor_id
                              WHERE p.email = %s AND a.appointment_id = %s
                              AND a.status = 'pending' AND a.rebooking_status = 'pending'
                              AND t.slot_date + t.start_time > clinic_now()
                              FOR UPDATE OF a''', [request.user.username, appointment_id])
            old = cursor.fetchone()
            if old is None:
                return Response({'detail': 'Pending appointment not found.'}, status=404)
            patient_id, reason, specialty_id, old_slot = old
            cursor.execute('SELECT specialty_id FROM v_free_slots WHERE slot_id = %s', [slot_id])
            target = cursor.fetchone()
            if slot_id == old_slot or target is None or target[0] != specialty_id:
                return Response({'detail': 'Choose a free slot of the same specialty.'}, status=400)
            cursor.execute('SELECT book_appointment(%s, %s, %s)', [patient_id, slot_id, reason])
            new_id = cursor.fetchone()[0]
            cursor.execute("UPDATE appointments SET status='cancelled', rebooking_status='declined' WHERE appointment_id=%s", [appointment_id])
            cursor.execute("UPDATE appointments SET rebooking_status='approved' WHERE appointment_id=%s", [new_id])
    except DatabaseError:
        return Response({'detail': 'Could not reserve this time. Refresh and try again.'}, status=409)
    return Response({'appointment_id': new_id, 'detail': 'Alternative appointment confirmed.'})
