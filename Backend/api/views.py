import re
from datetime import date, datetime

from django.contrib.auth import authenticate
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Doctors, Patients, PhoneCountries, Specialties
from .roles import get_role, role_required
from .serializers import DoctorSerializer
from .throttles import LoginThrottle, PasswordChangeThrottle, RegisterThrottle
from .authentication import expires_at, issue_token

# Public endpoints (doctors, free slots, login, register, phone countries) have @authentication_classes([]):
# the token is not checked there. Without it, an old token left in the browser (for example after the
# database was recreated) would give 401 even on the login page, and the user could not log in again.
@api_view(['GET'])
@authentication_classes([])
def doctors_list(request):
    doctors = Doctors.objects.filter(is_active=True).select_related('specialty').order_by('full_name')
    data = DoctorSerializer(doctors, many=True).data
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT doctor_id, round(avg(rating)::numeric, 1), count(*)::integer
            FROM doctor_reviews GROUP BY doctor_id
        """)
        ratings = {row[0]: (float(row[1]), row[2]) for row in cursor.fetchall()}
        cursor.execute("""
            SELECT doctor_id, comment FROM (
                SELECT doctor_id, comment, row_number() OVER (
                    PARTITION BY doctor_id ORDER BY created_at DESC, review_id DESC
                ) AS review_order FROM doctor_reviews
            ) ranked WHERE review_order <= 3
        """)
        latest_reviews = {}
        for doctor_id, comment in cursor.fetchall():
            latest_reviews.setdefault(doctor_id, []).append(comment)
    for doctor in data:
        average, count = ratings.get(doctor['doctor_id'], (None, 0))
        doctor['average_rating'] = average
        doctor['rating_count'] = count
        doctor['latest_reviews'] = latest_reviews.get(doctor['doctor_id'], [])
    return Response(data)

# Task 10 - Altynai: free slots endpoint for the auto-refreshing slots page
@api_view(['GET'])
@authentication_classes([])
def free_slots_list(request):
    with connection.cursor() as cursor:
        # Keep a rolling two-week window available as old generated slots expire.
        cursor.execute('SELECT generate_slots(clinic_today() + 1, clinic_today() + 14, 30)')
        cursor.execute("""
            SELECT slot_id, doctor_id, doctor_name, specialty_id, specialty,
                   consultation_fee_kzt, slot_date, start_time, end_time
            FROM v_free_slots
            ORDER BY slot_date, start_time
        """)
        columns = [column[0] for column in cursor.description]
        slots = [dict(zip(columns, row)) for row in cursor.fetchall()]

    return Response(slots)

# Week 13 - Rostislav: one readable answer for errors of the DB function book_appointment()
# (used by the patient's booking and by the administrator's booking for a patient).
def _booking_error(error):
    message = str(error).lower()
    if 'already taken' in message or 'unique' in message:
        detail = 'This time was just booked by someone else. Please choose another slot.'
    elif 'unavailable' in message:
        detail = 'The doctor is unavailable at this time. Please choose another slot.'
    elif 'past' in message or 'does not exist' in message or 'inactive' in message:
        detail = 'This appointment time is no longer available. Please choose another slot.'
    else:
        detail = 'The appointment could not be created. Please try again.'
    return Response({'detail': detail}, status=409)

@api_view(['POST'])
@role_required('patient')
def book_appointment(request):
    try:
        slot_id = int(request.data.get('slot_id'))
    except (TypeError, ValueError):
        return Response({'detail': 'Choose a valid appointment time.'}, status=400)

    reason = str(request.data.get('reason', '')).strip() or None
    if reason and len(reason) > 1000:
        return Response({'detail': 'The visit reason must be 1000 characters or fewer.'}, status=400)

    patient = Patients.objects.filter(email=request.user.username).first()
    if patient is None:
        return Response({'detail': 'Patient profile was not found.'}, status=404)

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute('SELECT book_appointment(%s, %s, %s)', [patient.patient_id, slot_id, reason])
                appointment_id = cursor.fetchone()[0]
    except DatabaseError as error:
        return _booking_error(error)

    return Response({
        'appointment_id': appointment_id,
        'status': 'booked',
        'detail': 'Appointment created and confirmed successfully.',
    }, status=201)


@api_view(['GET', 'POST'])
@role_required('admin')
def admin_appointments(request):
    if request.method == 'GET':
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT a.appointment_id, a.status, a.reason, p.full_name AS patient_name,
                       t.doctor_id, d.specialty_id,
                       d.full_name AS doctor_name, s.name AS specialty,
                       t.slot_date, t.start_time, t.end_time
                FROM appointments a
                JOIN patients p ON p.patient_id = a.patient_id
                JOIN time_slots t ON t.slot_id = a.slot_id
                JOIN doctors d ON d.doctor_id = t.doctor_id
                JOIN specialties s ON s.specialty_id = d.specialty_id
                WHERE a.status = 'booked'
                ORDER BY t.slot_date, t.start_time
            """)
            columns = [column[0] for column in cursor.description]
            appointments = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return Response(appointments)

    try:
        appointment_id = int(request.data.get('appointment_id'))
    except (TypeError, ValueError):
        return Response({'detail': 'Choose a valid appointment.'}, status=400)

    with connection.cursor() as cursor:
        cursor.execute("""
            UPDATE appointments
            SET status = 'cancelled'
            WHERE appointment_id = %s AND status = 'booked'
            RETURNING appointment_id
        """, [appointment_id])
        cancelled_id = cursor.fetchone()
    if cancelled_id is None:
        return Response({'detail': 'This appointment is no longer active.'}, status=409)
    return Response({'appointment_id': cancelled_id[0], 'detail': 'Appointment cancelled.'})

# Week 13 - Rostislav: the administrator finds a patient (by name, email or phone) to book for him.
# At least 2 characters; at most 20 results.
@api_view(['GET'])
@role_required('admin')
def admin_patients(request):
    query = str(request.query_params.get('q', '')).strip()
    if len(query) < 2:
        return Response({'detail': 'Enter at least 2 characters of the name, email or phone.'}, status=400)

    condition = Q(full_name__icontains=query) | Q(email__icontains=query)
    digits = re.sub(r'\D', '', query)
    if len(digits) >= 3:
        condition |= Q(phone__contains=digits)

    patients = Patients.objects.filter(condition).order_by('full_name')[:20]
    return Response([
        {
            'patient_id': p.patient_id,
            'full_name': p.full_name,
            'email': p.email,
            'phone': p.phone,
            'birth_date': p.birth_date,
        }
        for p in patients
    ])

# Week 13 - Rostislav: the administrator books a free slot for a patient
# (for example, when the patient calls the clinic). The same DB function as the patient's booking.
@api_view(['POST'])
@role_required('admin')
def admin_book_appointment(request):
    try:
        patient_id = int(request.data.get('patient_id'))
        slot_id = int(request.data.get('slot_id'))
    except (TypeError, ValueError):
        return Response({'detail': 'Choose a patient and an appointment time.'}, status=400)

    reason = str(request.data.get('reason') or '').strip() or None
    if reason and len(reason) > 1000:
        return Response({'detail': 'The visit reason must be 1000 characters or fewer.'}, status=400)

    if not Patients.objects.filter(patient_id=patient_id).exists():
        return Response({'detail': 'Patient not found.'}, status=404)

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute('SELECT book_appointment(%s, %s, %s)', [patient_id, slot_id, reason])
                appointment_id = cursor.fetchone()[0]
    except DatabaseError as error:
        return _booking_error(error)

    return Response({
        'appointment_id': appointment_id,
        'status': 'booked',
        'detail': 'Appointment booked for the patient.',
    }, status=201)

@api_view(['POST'])
@authentication_classes([])
@throttle_classes([LoginThrottle])   # Task 11 - Amina: max 5 login attempts per minute from one IP
def login(request):
    email = request.data.get('email', '')
    password = request.data.get('password', '')
    # Week 13 - Rostislav: a deactivated doctor cannot log in (the account gets is_active = False).
    # The message is shown only if the password is right, so nobody can check emails by guessing.
    blocked = User.objects.filter(username__iexact=email, is_active=False).first()
    if blocked is not None and blocked.check_password(password):
        return Response({'detail': 'Your account is deactivated. Please contact the clinic administrator.'},
                        status=403)
    user = authenticate(request, username=email, password=password)
    if user is None:
        return Response({'detail': 'Wrong email or password'}, status=401)
    token = issue_token(user)   # Week 12 - Amina: an expired token is replaced by a new one
    return Response({'token': token.key, 'email': user.username, 'role': get_role(user),
                     'expires_at': expires_at(token)})


@api_view(['GET'])
@role_required('patient', 'doctor', 'admin', 'manager')
def me(request):
    return Response({'email': request.user.username, 'role': get_role(request.user)})

# Countries for the phone selector on the registration page (public).
@api_view(['GET'])
@authentication_classes([])
def phone_countries_list(request):
    countries = PhoneCountries.objects.filter(is_active=True).values(
        'country_code', 'name', 'dial_code', 'min_digits', 'max_digits', 'example_mask')
    return Response(list(countries))


def _parse_phone(country_code, raw_phone):
    """Country + number without the code -> (country, phone in E.164, error text or None).
    E.164 = "+" + country dial code + digits, e.g. +77011234567. Used by registration and the profile."""
    digits = re.sub(r'\D', '', str(raw_phone or ''))
    country = PhoneCountries.objects.filter(
        country_code=str(country_code or '').strip().upper(), is_active=True).first()
    if country is None:
        return None, None, 'Choose the country of your phone number.'
    if not country.min_digits <= len(digits) <= country.max_digits:
        need = (str(country.min_digits) if country.min_digits == country.max_digits
                else f'{country.min_digits}-{country.max_digits}')
        return country, None, (f'For {country.name} the phone number without the country code '
                               f'must have {need} digits, you entered {len(digits)}.')
    return country, '+' + country.dial_code + digits, None


def _db_error_message(error):
    """Readable text for an error raised by a PostgreSQL constraint or trigger."""
    text = str(error)
    if 'ux_patients_phone' in text:
        return 'This phone number is already registered.'
    if 'email' in text or 'username' in text:
        return 'This email is already registered.'
    return 'The data could not be saved: ' + text.strip().splitlines()[0]


# Public registration. It always creates a PATIENT: the role is never taken from the request,
# so nobody can register himself as a doctor, administrator or manager.
@api_view(['POST'])
@authentication_classes([])
@throttle_classes([RegisterThrottle])
def register(request):
    data = request.data
    full_name = str(data.get('full_name', '')).strip()
    email = str(data.get('email', '')).strip().lower()
    password = str(data.get('password', ''))
    phone_country = str(data.get('phone_country', '')).strip().upper()
    digits = re.sub(r'\D', '', str(data.get('phone', '')))

    if not full_name or len(full_name) > 120:
        return Response({'detail': 'Enter your full name (up to 120 characters).'}, status=400)
    try:
        validate_email(email)
    except ValidationError:
        return Response({'detail': 'Enter a valid email.'}, status=400)
    if len(email) > 150:
        return Response({'detail': 'The email is too long.'}, status=400)
    try:
        birth_date = date.fromisoformat(str(data.get('birth_date', '')))
    except ValueError:
        return Response({'detail': 'Enter a valid date of birth.'}, status=400)
    if birth_date < date(1900, 1, 1) or birth_date > timezone.localdate():
        return Response({'detail': 'The date of birth must be between 1900 and today.'}, status=400)

    country, full_phone, phone_error = _parse_phone(phone_country, digits)
    if phone_error:
        return Response({'detail': phone_error}, status=400)

    try:
        validate_password(password, user=User(username=email, email=email))
    except ValidationError as e:
        return Response({'detail': ' '.join(e.messages)}, status=400)

    # The database checks the length again for the chosen country (trigger trg_patients_phone)
    # and keeps the phone unique (index ux_patients_phone): one person = one account.
    if Patients.objects.filter(phone=full_phone).exists():
        return Response({'detail': 'This phone number is already registered.'}, status=400)

    # The email is the login (User.username), so it must be free in all three places:
    # login accounts, patients and doctors.
    if (User.objects.filter(username__iexact=email).exists()
            or Patients.objects.filter(email=email).exists()
            or Doctors.objects.filter(email=email).exists()):
        return Response({'detail': 'This email is already registered.'}, status=400)

    # Task 11 - Amina: the password is stored ONLY as a hash (Argon2, see PASSWORD_HASHERS in settings.py)
    # and ONLY in the Django login account. The patients table has no password column any more.
    try:
        # the patient row and the login account are created together or not at all
        with transaction.atomic():
            Patients.objects.create(
                full_name=full_name,
                email=email,
                phone_country=country,
                phone=full_phone,
                birth_date=birth_date,
                created_at=timezone.now(),
            )
            user = User.objects.create_user(username=email, email=email, password=password)
            group, _ = Group.objects.get_or_create(name='patient')
            user.groups.add(group)
    except IntegrityError as e:
        return Response({'detail': _db_error_message(e)}, status=400)

    token = issue_token(user)
    return Response({'token': token.key, 'email': user.username, 'role': 'patient'}, status=201)

# ---- Administrator: doctors ----------------------------------------------------------

# Specialties for the "add doctor" form.
@api_view(['GET'])
@role_required('admin')
def specialties_list(request):
    rows = Specialties.objects.filter(is_active=True).order_by('name').values('specialty_id', 'name')
    return Response(list(rows))

# Default working time of a new doctor (same as in the seed data): Monday-Friday 09:00-18:00,
# lunch 13:00-14:00. Slots are generated for the next 14 days in 30-minute steps.
# The schedule can be changed later in weekly_schedules.
DEFAULT_SLOT_MINUTES = 30
DEFAULT_SLOT_DAYS_AHEAD = 14


def _create_default_schedule(doctor_id):
    """Creates the weekly schedule and the slots of a new doctor. Returns the number of slots."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO weekly_schedules
                (doctor_id, day_of_week, start_time, end_time, lunch_start, lunch_end, is_active)
            SELECT %s::integer, d.day_of_week, TIME '09:00', TIME '18:00', TIME '13:00', TIME '14:00', true
            FROM generate_series(1, 5) AS d(day_of_week)
            """,
            [doctor_id],
        )
        cursor.execute(
            f'SELECT generate_slots(clinic_today() + 1, clinic_today() + {DEFAULT_SLOT_DAYS_AHEAD}, '
            f'{DEFAULT_SLOT_MINUTES})'
        )
        cursor.execute(
            'SELECT count(*) FROM time_slots WHERE doctor_id = %s AND slot_date > clinic_today()',
            [doctor_id],
        )
        return cursor.fetchone()[0]

# Week 13 - Rostislav: one place for the doctor card fields, used by "add doctor" and "edit doctor".
def _admin_doctor_dict(d):
    return {
        'doctor_id': d.doctor_id,
        'full_name': d.full_name,
        'email': d.email,
        'specialty_id': d.specialty.specialty_id,
        'specialty': d.specialty.name,
        'room_number': d.room_number,
        'consultation_fee_kzt': d.consultation_fee_kzt,
        'is_active': d.is_active,
    }


def _doctor_fields(data):
    """Checks the doctor card fields. Returns (fields, None) or (None, error response)."""
    full_name = str(data.get('full_name') or '').strip()
    room_number = str(data.get('room_number') or '').strip()

    if not full_name or len(full_name) > 120:
        return None, Response({'detail': 'Enter the full name (up to 120 characters).'}, status=400)
    if len(room_number) > 10:
        return None, Response({'detail': 'The room number can have up to 10 characters.'}, status=400)
    try:
        fee = int(data.get('consultation_fee_kzt'))
    except (TypeError, ValueError):
        return None, Response({'detail': 'Enter the consultation fee as a number.'}, status=400)
    if not 0 <= fee <= 200000:
        return None, Response({'detail': 'The fee must be between 0 and 200000 KZT.'}, status=400)
    try:
        specialty_id = int(data.get('specialty_id'))
    except (TypeError, ValueError):
        return None, Response({'detail': 'Choose a specialty.'}, status=400)
    specialty = Specialties.objects.filter(specialty_id=specialty_id, is_active=True).first()
    if specialty is None:
        return None, Response({'detail': 'Choose a specialty.'}, status=400)

    return {
        'full_name': full_name,
        'room_number': room_number or None,
        'consultation_fee_kzt': fee,
        'specialty': specialty,
    }, None


# GET: all doctors (also inactive ones). POST: add a doctor = doctor card + login account.
# Only the administrator can do it; the account always gets the role "doctor".
@api_view(['GET', 'POST'])
@role_required('admin')
def admin_doctors(request):
    if request.method == 'GET':
        doctors = Doctors.objects.select_related('specialty').order_by('doctor_id')
        return Response([_admin_doctor_dict(d) for d in doctors])

    data = request.data
    fields, error = _doctor_fields(data)
    if error:
        return error

    email = str(data.get('email', '')).strip().lower()
    password = str(data.get('password', ''))
    try:
        validate_email(email)
    except ValidationError:
        return Response({'detail': 'Enter a valid email.'}, status=400)
    if len(email) > 150:
        return Response({'detail': 'The email is too long.'}, status=400)
    try:
        validate_password(password, user=User(username=email, email=email))
    except ValidationError as e:
        return Response({'detail': ' '.join(e.messages)}, status=400)

    if (User.objects.filter(username__iexact=email).exists()
            or Patients.objects.filter(email=email).exists()
            or Doctors.objects.filter(email=email).exists()):
        return Response({'detail': 'This email is already used.'}, status=400)

    try:
        # the doctor card and the login account are created together or not at all
        with transaction.atomic():
            doctor = Doctors.objects.create(email=email, is_active=True, **fields)
            user = User.objects.create(username=email, email=email, password=make_password(password))
            group, _ = Group.objects.get_or_create(name='doctor')
            user.groups.add(group)
            # inside the same transaction: if the schedule fails, the doctor and the account are not created either
            slots_created = _create_default_schedule(doctor.doctor_id)
    except IntegrityError as e:
        return Response({'detail': _db_error_message(e)}, status=400)

    return Response({'doctor_id': doctor.doctor_id, 'email': email, 'role': 'doctor',
                     'slots_created': slots_created}, status=201)


# Week 13 - Rostislav: edit a doctor's card (also an inactive one).
# The email is not changed here: it is the doctor's login.
# Booked appointments stay as they are; a new fee is used only for new bookings.
@api_view(['PATCH'])
@role_required('admin')
def edit_doctor(request, doctor_id):
    fields, error = _doctor_fields(request.data)
    if error:
        return error

    try:
        with transaction.atomic():
            doctor = Doctors.objects.select_for_update().filter(doctor_id=doctor_id).first()
            if doctor is None:
                return Response({'detail': 'Doctor not found'}, status=404)
            for name, value in fields.items():
                setattr(doctor, name, value)
            doctor.save(update_fields=['full_name', 'room_number', 'consultation_fee_kzt', 'specialty'])
    except IntegrityError as e:
        return Response({'detail': _db_error_message(e)}, status=400)

    return Response({**_admin_doctor_dict(doctor), 'detail': 'Doctor profile updated.'})

# ---- Reports: administrator and manager (read-only) -----------------------------------

# Report data is aggregated by doctor and appointment date. No patient data is returned.
def _report_filters(request):
    from_value = request.query_params.get('date_from')
    to_value = request.query_params.get('date_to')
    try:
        if from_value or to_value:
            date_from = date.fromisoformat(from_value or to_value)
            date_to = date.fromisoformat(to_value or from_value)
        else:
            with connection.cursor() as cursor:
                cursor.execute('SELECT clinic_today(), clinic_today() + 14')
                date_from, date_to = cursor.fetchone()
    except (TypeError, ValueError):
        return None, None, None, Response(
            {'detail': 'Dates must use YYYY-MM-DD format.'}, status=400
        )
    if date_from > date_to:
        return None, None, None, Response(
            {'detail': 'The start date must be on or before the end date.'}, status=400
        )

    doctor_value = request.query_params.get('doctor_id')
    doctor_id = None
    if doctor_value:
        try:
            doctor_id = int(doctor_value)
        except (TypeError, ValueError):
            return None, None, None, Response({'detail': 'Choose a valid doctor.'}, status=400)
        if doctor_id <= 0 or not Doctors.objects.filter(doctor_id=doctor_id).exists():
            return None, None, None, Response({'detail': 'Choose a valid doctor.'}, status=400)
    return date_from, date_to, doctor_id, None


def _doctor_load_rows(date_from, date_to, doctor_id=None):
    query = """
        SELECT d.doctor_id, d.full_name AS doctor_name,
               count(DISTINCT t.slot_id)::integer AS total_slots,
               count(a.appointment_id) FILTER (WHERE a.status = 'booked')::integer AS booked_appointments,
               count(a.appointment_id) FILTER (WHERE a.status = 'pending')::integer AS pending_appointments,
               count(a.appointment_id) FILTER (WHERE a.status = 'completed')::integer AS completed_appointments,
               count(a.appointment_id) FILTER (WHERE a.status = 'cancelled')::integer AS cancelled_appointments,
               count(a.appointment_id) FILTER (WHERE a.status = 'no_show')::integer AS no_show_appointments
        FROM doctors d
        LEFT JOIN time_slots t ON t.doctor_id = d.doctor_id
             AND t.slot_date BETWEEN %s AND %s
        LEFT JOIN appointments a ON a.slot_id = t.slot_id
    """
    params = [date_from, date_to]
    if doctor_id is not None:
        query += ' WHERE d.doctor_id = %s'
        params.append(doctor_id)
    query += ' GROUP BY d.doctor_id, d.full_name ORDER BY d.full_name'
    with connection.cursor() as cursor:
        cursor.execute(query, params)
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


@api_view(['GET'])
@role_required('admin', 'manager')
def report_doctors(request):
    with connection.cursor() as cursor:
        cursor.execute('SELECT doctor_id, full_name FROM doctors ORDER BY full_name')
        doctors = [{'doctor_id': row[0], 'full_name': row[1]} for row in cursor.fetchall()]
    return Response(doctors)


@api_view(['GET'])
@role_required('admin', 'manager')
def doctor_load_report(request):
    date_from, date_to, doctor_id, error = _report_filters(request)
    if error:
        return error
    return Response(_doctor_load_rows(date_from, date_to, doctor_id))


@api_view(['GET'])
@role_required('admin', 'manager')
def download_doctor_load_report(request):
    """Download the same filtered, aggregated rows shown in the manager report."""
    date_from, date_to, doctor_id, error = _report_filters(request)
    if error:
        return error
    rows = _doctor_load_rows(date_from, date_to, doctor_id)
    doctor_label = rows[0]['doctor_name'] if doctor_id is not None and rows else 'All doctors'

    from io import BytesIO
    from zipfile import ZIP_DEFLATED, ZipFile
    from xml.sax.saxutils import escape

    headers = ['Doctor', 'Total slots', 'Booked', 'Pending', 'Completed',
               'Cancelled', 'No-show', 'Utilization (%)']
    values = [
        ['Clinic workload report'],
        ['Period', date_from.isoformat(), 'to', date_to.isoformat()],
        ['Doctor', doctor_label],
        [],
        headers,
    ]
    for row in rows:
        occupied_visits = (row['booked_appointments'] + row['pending_appointments']
                           + row['completed_appointments'] + row['no_show_appointments'])
        utilization = min(100, round(100 * occupied_visits / row['total_slots'])) if row['total_slots'] else 0
        values.append([
            row['doctor_name'], row['total_slots'], row['booked_appointments'],
            row['pending_appointments'], row['completed_appointments'],
            row['cancelled_appointments'], row['no_show_appointments'], utilization,
        ])

    def make_cell(value, column, row):
        address = f'{column}{row}'
        if isinstance(value, (int, float)):
            return f'<c r="{address}"><v>{value}</v></c>'
        return f'<c r="{address}" t="inlineStr"><is><t>{escape(str(value))}</t></is></c>'

    sheet_rows = []
    for row_number, values_row in enumerate(values, 1):
        cells = ''.join(make_cell(value, chr(65 + index), row_number)
                        for index, value in enumerate(values_row))
        sheet_rows.append(f'<row r="{row_number}">{cells}</row>')
    worksheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                 '<sheetData>' + ''.join(sheet_rows) + '</sheetData></worksheet>')
    content_types = ('<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>')
    workbook_xml = ('<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Doctor workload" sheetId="1" r:id="rId1"/></sheets></workbook>')
    workbook_rels = ('<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>')
    output = BytesIO()
    with ZipFile(output, 'w', ZIP_DEFLATED) as xlsx:
        xlsx.writestr('[Content_Types].xml', content_types)
        xlsx.writestr('_rels/.rels', root_rels)
        xlsx.writestr('xl/workbook.xml', workbook_xml)
        xlsx.writestr('xl/_rels/workbook.xml.rels', workbook_rels)
        xlsx.writestr('xl/worksheets/sheet1.xml', worksheet)
    response = HttpResponse(output.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="clinic-workload-report.xlsx"'
    return response


@api_view(['POST'])
@role_required('patient')
def submit_doctor_review(request):
    try:
        appointment_id = int(request.data.get('appointment_id'))
        rating = int(request.data.get('rating'))
    except (TypeError, ValueError):
        return Response({'detail': 'Choose an appointment and a rating from 1 to 5.'}, status=400)
    comment = str(request.data.get('comment', '')).strip()
    if not 1 <= rating <= 5:
        return Response({'detail': 'Rating must be between 1 and 5.'}, status=400)
    if not comment or len(comment) > 1000:
        return Response({'detail': 'Write a review of up to 1000 characters.'}, status=400)
    patient = Patients.objects.filter(email=request.user.username).first()
    if patient is None:
        return Response({'detail': 'Patient profile was not found.'}, status=404)
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO doctor_reviews (appointment_id, patient_id, doctor_id, rating, comment)
                SELECT a.appointment_id, a.patient_id, t.doctor_id, %s, %s
                FROM appointments a JOIN time_slots t ON t.slot_id = a.slot_id
                WHERE a.appointment_id = %s AND a.patient_id = %s AND a.status = 'completed'
                RETURNING review_id
            """, [rating, comment, appointment_id, patient.patient_id])
            result = cursor.fetchone()
    except IntegrityError:
        return Response({'detail': 'You have already reviewed this appointment.'}, status=409)
    if result is None:
        return Response({'detail': 'Only your completed appointments can be reviewed.'}, status=404)
    return Response({'review_id': result[0], 'detail': 'Thank you for your review.'}, status=201)

# ---- Task 11 - Amina: account security and the patient's contacts ----------------------

# Log out on the SERVER: the token is deleted, so a copied token stops working too.
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def logout(request):
    Token.objects.filter(user=request.user).delete()
    return Response(status=204)


# Change password: the old password is required, the new one goes through the same rules as at registration.
# After the change all old tokens are deleted (other devices are logged out) and a new token is returned.
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@throttle_classes([PasswordChangeThrottle])
def change_password(request):
    user = request.user
    old_password = str(request.data.get('old_password', ''))
    new_password = str(request.data.get('new_password', ''))
    if not user.check_password(old_password):
        return Response({'detail': 'The current password is wrong.'}, status=400)
    if new_password == old_password:
        return Response({'detail': 'The new password must be different from the current one.'}, status=400)
    try:
        validate_password(new_password, user=user)
    except ValidationError as e:
        return Response({'detail': ' '.join(e.messages)}, status=400)
    user.set_password(new_password)   # Argon2 hash with a new random salt
    user.save(update_fields=['password'])
    Token.objects.filter(user=user).delete()
    token = Token.objects.create(user=user)
    return Response({'token': token.key, 'email': user.username, 'role': get_role(user)})


def _phone_country_dict(country):
    return {'country_code': country.country_code, 'name': country.name, 'dial_code': country.dial_code,
            'min_digits': country.min_digits, 'max_digits': country.max_digits,
            'example_mask': country.example_mask}


def _patient_contacts(patient):
    return {
        'full_name': patient.full_name,
        'email': patient.email,
        'phone': patient.phone,
        'phone_country': _phone_country_dict(patient.phone_country),
        'birth_date': patient.birth_date,
    }


# GET: own profile. A patient also gets the contacts (phone with country, date of birth),
# a doctor gets the specialty and room. Only the OWN record: it is found by the email of the token's user.
# PATCH (patient): change the phone country and number. Checked here and again by the database trigger.
@api_view(['GET', 'PATCH'])
@role_required('patient', 'doctor', 'admin', 'manager')
def my_profile(request):
    role = get_role(request.user)
    email = request.user.username
    patient = None
    if role == 'patient':
        patient = Patients.objects.select_related('phone_country').filter(email=email).first()

    if request.method == 'PATCH':
        if patient is None:
            return Response({'detail': 'Only a patient can change the phone here.'}, status=403)
        country, full_phone, phone_error = _parse_phone(
            request.data.get('phone_country'), request.data.get('phone'))
        if phone_error:
            return Response({'detail': phone_error}, status=400)
        if Patients.objects.filter(phone=full_phone).exclude(patient_id=patient.patient_id).exists():
            return Response({'detail': 'This phone number is already registered.'}, status=400)
        try:
            with transaction.atomic():
                Patients.objects.filter(patient_id=patient.patient_id).update(
                    phone_country=country, phone=full_phone)
        except IntegrityError as e:
            return Response({'detail': _db_error_message(e)}, status=400)
        patient = Patients.objects.select_related('phone_country').get(patient_id=patient.patient_id)

    data = {'email': email, 'role': role}
    if patient is not None:
        data['contacts'] = _patient_contacts(patient)
    elif role == 'doctor':
        doctor = Doctors.objects.select_related('specialty').filter(email=email).first()
        if doctor is not None:
            data['doctor'] = {'full_name': doctor.full_name, 'specialty': doctor.specialty.name,
                              'room_number': doctor.room_number}
    return Response(data)


# The patient's OWN appointments with the reason for the visit (newest first).
# Other patients' appointments are never returned: the filter is by the email of the logged-in user.
@api_view(['GET'])
@role_required('patient')
def my_appointments(request):
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT a.appointment_id, a.status, a.rebooking_status, a.reason, t.slot_date, t.start_time, t.end_time,
                   d.doctor_id, d.full_name AS doctor_name, s.name AS specialty, d.room_number,
                   r.rating AS my_rating, r.comment AS my_review
            FROM appointments a
            JOIN patients p    ON p.patient_id = a.patient_id
            JOIN time_slots t  ON t.slot_id = a.slot_id
            JOIN doctors d     ON d.doctor_id = t.doctor_id
            JOIN specialties s ON s.specialty_id = d.specialty_id
            LEFT JOIN doctor_reviews r ON r.appointment_id = a.appointment_id
            WHERE p.email = %s
            ORDER BY t.slot_date DESC, t.start_time DESC
        """, [request.user.username])
        columns = [column[0] for column in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    return Response(rows)


@api_view(['POST'])
@role_required('patient')
def cancel_my_appointment(request):
    try:
        appointment_id = int(request.data.get('appointment_id'))
    except (TypeError, ValueError):
        return Response({'detail': 'Choose a valid appointment.'}, status=400)

    patient = Patients.objects.filter(email=request.user.username).first()
    if patient is None:
        return Response({'detail': 'Patient profile was not found.'}, status=404)

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    'SELECT cancel_appointment(%s, %s)',
                    [appointment_id, patient.patient_id]
                )
    except DatabaseError:
        return Response(
            {'detail': 'This appointment is no longer active or does not belong to you.'},
            status=409
        )

    return Response({
        'appointment_id': appointment_id,
        'status': 'cancelled',
        'detail': 'Your appointment was cancelled.'
    })


@api_view(['POST'])
@role_required('patient')
def respond_to_rebooking(request):
    """Approve or decline only this patient's pending automatic reassignment."""
    try:
        appointment_id = int(request.data.get('appointment_id'))
        if appointment_id <= 0:
            raise ValueError()
    except (ValueError, TypeError):
        return Response({'detail': 'Choose a valid appointment.'}, status=400)
    decision = request.data.get('decision')
    if decision not in ('approve', 'decline'):
        return Response({'detail': 'Decision must be approve or decline.'}, status=400)
    patient = Patients.objects.filter(email=request.user.username).first()
    if patient is None:
        return Response({'detail': 'Patient profile was not found.'}, status=404)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("""SELECT a.status, a.rebooking_status, t.slot_date, t.start_time
                              FROM appointments a JOIN time_slots t ON t.slot_id = a.slot_id
                              WHERE a.appointment_id = %s AND a.patient_id = %s
                              FOR UPDATE OF a""", [appointment_id, patient.patient_id])
            row = cursor.fetchone()
            if row is None:
                return Response({'detail': 'Appointment not found.'}, status=404)
            status_value, rebooking_status, slot_date, start_time = row
            if status_value != 'pending' or rebooking_status != 'pending':
                return Response({'detail': 'This appointment is not awaiting your decision.'}, status=409)
            if timezone.now() >= timezone.make_aware(
                    datetime.combine(slot_date, start_time),
                    timezone.get_current_timezone()):
                return Response({'detail': 'This appointment time has already passed.'}, status=409)
            new_status = 'booked' if decision == 'approve' else 'cancelled'
            new_rebooking = 'approved' if decision == 'approve' else 'declined'
            cursor.execute("""UPDATE appointments SET status = %s, rebooking_status = %s
                              WHERE appointment_id = %s""",
                           [new_status, new_rebooking, appointment_id])
    return Response({'appointment_id': appointment_id, 'status': new_status,
                     'rebooking_status': new_rebooking,
                     'detail': 'Rebooked appointment ' + new_rebooking + '.'})


@api_view(['POST'])
@role_required('admin')
def deactivate_doctor(request, doctor_id):
    with transaction.atomic():
        doctor = Doctors.objects.select_for_update().filter(doctor_id=doctor_id).first()
        if doctor is None:
            return Response({'detail': 'Doctor not found'}, status=404)
        if not doctor.is_active:
            return Response({'detail': 'Doctor is already inactive'}, status=409)
        doctor.is_active = False
        doctor.save(update_fields=['is_active'])
        # Week 13 - Rostislav: the doctor's login is blocked and the open sessions are closed
        User.objects.filter(username__iexact=doctor.email).update(is_active=False)
        Token.objects.filter(user__username__iexact=doctor.email).delete()
    return Response({
        'doctor_id': doctor_id,
        'is_active': False,
        'detail': 'Doctor deactivated; future bookings processed by database trigger',
    }, status=200)

# Week 13 - Rostislav: reactivate a doctor.
# The doctor card and the login become active again, and slots are generated for the next 14 days
# from the doctor's weekly schedule (generate_slots() skips slots that already exist).
# Appointments cancelled at deactivation are NOT restored: patients book again.
def _generate_slots_ahead():
    with connection.cursor() as cursor:
        cursor.execute(
            f'SELECT generate_slots(clinic_today() + 1, clinic_today() + {DEFAULT_SLOT_DAYS_AHEAD}, '
            f'{DEFAULT_SLOT_MINUTES})'
        )


@api_view(['POST'])
@role_required('admin')
def activate_doctor(request, doctor_id):
    with transaction.atomic():
        doctor = Doctors.objects.select_for_update().filter(doctor_id=doctor_id).first()
        if doctor is None:
            return Response({'detail': 'Doctor not found'}, status=404)
        if doctor.is_active:
            return Response({'detail': 'Doctor is already active'}, status=409)
        doctor.is_active = True
        doctor.save(update_fields=['is_active'])
        User.objects.filter(username__iexact=doctor.email).update(is_active=True)
        _generate_slots_ahead()
    return Response({
        'doctor_id': doctor_id,
        'is_active': True,
        'detail': 'Doctor activated; slots for the next 14 days are ready',
    }, status=200)

# Week 12 - Rostislav: reschedule an appointment.
# The work is done by the DB function reschedule_appointment(): cancel the old appointment + book the new slot,
# all or nothing (if the new slot is taken, the old appointment stays booked).
# Team rule: the appointment can be moved only to another free slot of the SAME doctor.
def _reschedule_error(error):
    """Readable answer for an error raised by reschedule_appointment() / book_appointment()."""
    code = getattr(error.__cause__, 'sqlstate', None)   # psycopg 3 keeps the PostgreSQL error code here
    if code == '23505':
        return Response({'detail': 'This time was just booked by someone else. Please choose another time.'}, status=409)
    if code == 'P0002':
        return Response({'detail': 'This appointment is no longer active or does not belong to you.'}, status=404)
    if 'unavailable' in str(error).lower():
        return Response({'detail': 'The doctor is unavailable on this date. Please choose another time.'}, status=409)
    return Response({'detail': 'This time is no longer available. Please choose another time.'}, status=409)


@api_view(['POST'])
@role_required('patient')
def reschedule_my_appointment(request):
    try:
        appointment_id = int(request.data.get('appointment_id'))
        new_slot_id = int(request.data.get('new_slot_id'))
    except (TypeError, ValueError):
        return Response({'detail': 'Choose a valid appointment and a new time.'}, status=400)

    patient = Patients.objects.filter(email=request.user.username).first()
    if patient is None:
        return Response({'detail': 'Patient profile was not found.'}, status=404)

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                # 1. The old appointment must be booked and belong to this patient
                cursor.execute("""
                    SELECT a.slot_id, t.doctor_id
                    FROM appointments a
                    JOIN time_slots t ON t.slot_id = a.slot_id
                    WHERE a.appointment_id = %s AND a.patient_id = %s AND a.status = 'booked'
                """, [appointment_id, patient.patient_id])
                old = cursor.fetchone()
                if old is None:
                    return Response({'detail': 'This appointment is no longer active or does not belong to you.'}, status=404)
                old_slot_id, doctor_id = old

                # 2. The new slot: not the same one and of the same doctor
                if new_slot_id == old_slot_id:
                    return Response({'detail': 'This is already the time of your appointment.'}, status=400)
                cursor.execute('SELECT doctor_id FROM time_slots WHERE slot_id = %s', [new_slot_id])
                new = cursor.fetchone()
                if new is None or new[0] != doctor_id:
                    return Response({'detail': 'You can move the appointment only to another time of the same doctor.'}, status=400)

                # 3. Cancel old + book new in one step (the DB checks: past, absence, taken)
                cursor.execute('SELECT reschedule_appointment(%s, %s, %s)',
                               [appointment_id, patient.patient_id, new_slot_id])
                new_appointment_id = cursor.fetchone()[0]
    except DatabaseError as error:
        return _reschedule_error(error)

    return Response({
        'old_appointment_id': appointment_id,
        'appointment_id': new_appointment_id,
        'status': 'booked',
        'detail': 'Your appointment was moved to the new time.',
    })

# Week 13 - Rostislav: the administrator moves any booked appointment.
# Team rule: to another free slot of the same doctor OR of another doctor with the same specialty
# (for example, from one therapist to another). The work is done by reschedule_appointment():
# cancel the old appointment + book the new slot, all or nothing; the reason for the visit is kept.
@api_view(['POST'])
@role_required('admin')
def admin_reschedule_appointment(request):
    try:
        appointment_id = int(request.data.get('appointment_id'))
        new_slot_id = int(request.data.get('new_slot_id'))
    except (TypeError, ValueError):
        return Response({'detail': 'Choose a valid appointment and a new time.'}, status=400)

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                # 1. The appointment must be booked; we take its patient and the doctor's specialty
                cursor.execute("""
                    SELECT a.patient_id, a.slot_id, d.specialty_id
                    FROM appointments a
                    JOIN time_slots t ON t.slot_id = a.slot_id
                    JOIN doctors d ON d.doctor_id = t.doctor_id
                    WHERE a.appointment_id = %s AND a.status = 'booked'
                """, [appointment_id])
                old = cursor.fetchone()
                if old is None:
                    return Response({'detail': 'This appointment is no longer active.'}, status=404)
                patient_id, old_slot_id, specialty_id = old

                # 2. The new slot: not the same one, and its doctor has the same specialty
                if new_slot_id == old_slot_id:
                    return Response({'detail': 'This is already the time of this appointment.'}, status=400)
                cursor.execute("""
                    SELECT d.specialty_id
                    FROM time_slots t
                    JOIN doctors d ON d.doctor_id = t.doctor_id
                    WHERE t.slot_id = %s
                """, [new_slot_id])
                new = cursor.fetchone()
                if new is None or new[0] != specialty_id:
                    return Response({'detail': 'The appointment can be moved only to a doctor of the same specialty.'},
                                    status=400)

                # 3. Cancel old + book new in one step (the DB checks: past, inactive doctor, absence, taken)
                cursor.execute('SELECT reschedule_appointment(%s, %s, %s)',
                               [appointment_id, patient_id, new_slot_id])
                new_appointment_id = cursor.fetchone()[0]
    except DatabaseError as error:
        if getattr(error.__cause__, 'sqlstate', None) == 'P0002':
            return Response({'detail': 'This appointment is no longer active.'}, status=404)
        return _reschedule_error(error)

    return Response({
        'old_appointment_id': appointment_id,
        'appointment_id': new_appointment_id,
        'status': 'booked',
        'detail': 'The appointment was moved to the new time.',
    })


# Week 13 - Amina: change history of appointments (audit log), admin only.
# Rows are written by the database trigger trg_appointments_audit; the site can only read them.
# ?appointment_id=5 -> history of one appointment; otherwise the latest 200 changes.
@api_view(['GET'])
@role_required('admin')
def admin_audit_log(request):
    appointment_id = request.query_params.get('appointment_id')
    params = []
    where = ''
    if appointment_id:
        if not str(appointment_id).isdigit():
            return Response({'detail': 'appointment_id must be a number.'}, status=400)
        where = 'WHERE appointment_id = %s'
        params.append(int(appointment_id))
    with connection.cursor() as cursor:
        cursor.execute(f"""
            SELECT audit_id, appointment_id, action, old_status, new_status, old_rebooking, new_rebooking,
                   changed_by, db_user, changed_at, patient_name, doctor_name, slot_date, start_time,
                   old_slot_date, old_start_time
            FROM v_appointment_history
            {where}
            ORDER BY changed_at DESC, audit_id DESC
            LIMIT 200
        """, params)
        columns = [column[0] for column in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    return Response(rows)