import re
from datetime import date, datetime, time

from django.contrib.auth import authenticate
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.models import Count, Q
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
    # Keep a rolling two-week window available as old generated slots expire.
    _generate_slots_ahead()
    with connection.cursor() as cursor:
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
                  AND t.slot_date + t.start_time > clinic_now()   -- Week 14: only upcoming visits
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
        # Week 14 - Rostislav: a visit that has already started cannot be cancelled
        cursor.execute("""
            UPDATE appointments a
            SET status = 'cancelled'
            FROM time_slots t
            WHERE a.appointment_id = %s AND a.status = 'booked'
              AND t.slot_id = a.slot_id AND t.slot_date + t.start_time > clinic_now()
            RETURNING a.appointment_id
        """, [appointment_id])
        cancelled_id = cursor.fetchone()
    if cancelled_id is None:
        return Response({'detail': 'This appointment is no longer active or has already started.'}, status=409)
    return Response({'appointment_id': cancelled_id[0], 'detail': 'Appointment cancelled.'})

# ---- Administrator: patients (Week 14 - Rostislav) ----------------------------------------

def _patient_fields(data):
    """Name, email and date of birth from a form -> (values, error text or None).
    The same rules for the public registration and for the administrator's edit."""
    full_name = str(data.get('full_name', '')).strip()
    email = str(data.get('email', '')).strip().lower()
    if not full_name or len(full_name) > 120:
        return None, 'Enter the full name (up to 120 characters).'
    try:
        validate_email(email)
    except ValidationError:
        return None, 'Enter a valid email.'
    if len(email) > 150:
        return None, 'The email is too long.'
    try:
        birth_date = date.fromisoformat(str(data.get('birth_date', '')))
    except ValueError:
        return None, 'Enter a valid date of birth.'
    if birth_date < date(1900, 1, 1) or birth_date > timezone.localdate():
        return None, 'The date of birth must be between 1900 and today.'
    return {'full_name': full_name, 'email': email, 'birth_date': birth_date}, None


def _email_taken(email, except_patient_id=None):
    """The email is the login (User.username), so it must be free for login accounts, patients and doctors."""
    patients = Patients.objects.filter(email=email)
    if except_patient_id is not None:
        patients = patients.exclude(patient_id=except_patient_id)
    return (patients.exists()
            or Doctors.objects.filter(email=email).exists()
            or User.objects.filter(username__iexact=email).exists())


def _admin_patients_query():
    # number of active (booked) appointments, shown in the patients table
    return Patients.objects.select_related('phone_country').annotate(
        active_appointments=Count('appointments', filter=Q(appointments__status='booked')))


def _admin_patient_dict(p):
    prefix = '+' + p.phone_country.dial_code
    return {
        'patient_id': p.patient_id,
        'full_name': p.full_name,
        'email': p.email,
        'phone': p.phone,
        'phone_country': p.phone_country.country_code,
        # the number without the country code, for the edit form
        'phone_local': p.phone[len(prefix):] if p.phone.startswith(prefix) else p.phone,
        'birth_date': p.birth_date,
        'active_appointments': p.active_appointments,
    }

# Week 13 - Rostislav: the administrator finds a patient (by name, email or phone), for example to book for him.
# Week 14 - Rostislav: without a search text the first 50 patients (by name) are returned,
# for the "Patients" page of the admin panel. A search needs at least 2 characters; at most 50 results.
@api_view(['GET'])
@role_required('admin')
def admin_patients(request):
    query = str(request.query_params.get('q', '')).strip()
    patients = _admin_patients_query()
    if query:
        if len(query) < 2:
            return Response({'detail': 'Enter at least 2 characters of the name, email or phone.'}, status=400)
        condition = Q(full_name__icontains=query) | Q(email__icontains=query)
        digits = re.sub(r'\D', '', query)
        if len(digits) >= 3:
            condition |= Q(phone__contains=digits)
        patients = patients.filter(condition)
    return Response([_admin_patient_dict(p) for p in patients.order_by('full_name')[:50]])


# Week 14 - Rostislav: the administrator opens and edits a patient's data
# (for example, the patient called the clinic with a new phone, or the name has a typo).
# The email is also the login, so the patient row and the login account change together or not at all.
@api_view(['GET', 'PATCH'])
@role_required('admin')
def admin_patient_detail(request, patient_id):
    patient = _admin_patients_query().filter(patient_id=patient_id).first()
    if patient is None:
        return Response({'detail': 'Patient not found.'}, status=404)
    if request.method == 'GET':
        return Response(_admin_patient_dict(patient))

    values, error = _patient_fields(request.data)
    if error:
        return Response({'detail': error}, status=400)
    country, full_phone, phone_error = _parse_phone(request.data.get('phone_country'), request.data.get('phone'))
    if phone_error:
        return Response({'detail': phone_error}, status=400)
    if Patients.objects.filter(phone=full_phone).exclude(patient_id=patient_id).exists():
        return Response({'detail': 'This phone number is already registered.'}, status=400)

    old_email = patient.email.lower()
    email_changed = values['email'] != old_email
    if email_changed and _email_taken(values['email'], except_patient_id=patient_id):
        return Response({'detail': 'This email is already registered.'}, status=400)

    try:
        with transaction.atomic():
            Patients.objects.filter(patient_id=patient_id).update(
                phone_country=country, phone=full_phone, **values)
            if email_changed:
                User.objects.filter(username__iexact=old_email).update(
                    username=values['email'], email=values['email'])
    except IntegrityError as e:
        return Response({'detail': _db_error_message(e)}, status=400)

    data = _admin_patient_dict(_admin_patients_query().get(patient_id=patient_id))
    data['detail'] = 'Patient data saved.'
    return Response(data)


# Week 14 - Amina: password reset by the administrator (the site does not send email: Render's free plan
# blocks SMTP). The patient calls the clinic, the administrator presses "Reset password" and gets a temporary
# password. It is shown ONCE in the answer and never stored in clear text: only its Argon2 hash is saved,
# like any password. All tokens of the patient are deleted, so every device is logged out.
# The patient logs in with the temporary password and sets an own one in "Change password" (pages/me).
TEMP_PASSWORD_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789'   # no 0/O, 1/l/I


def _temporary_password():
    """3 groups of 4 random characters, e.g. Kx7m-Pq4r-Zt9w: easy to read over the phone, ~68 bits."""
    import secrets
    return '-'.join(''.join(secrets.choice(TEMP_PASSWORD_ALPHABET) for _ in range(4)) for _ in range(3))


@api_view(['POST'])
@role_required('admin')
def admin_reset_patient_password(request, patient_id):
    patient = Patients.objects.filter(patient_id=patient_id).first()
    if patient is None:
        return Response({'detail': 'Patient not found.'}, status=404)
    user = User.objects.filter(username__iexact=patient.email).first()
    if user is None:
        return Response({'detail': 'This patient has no login account.'}, status=404)
    if not user.is_active:
        return Response({'detail': 'This login account is deactivated.'}, status=409)

    password = _temporary_password()
    while True:   # practically always on the first try; the same rules as for any password
        try:
            validate_password(password, user=user)
            break
        except ValidationError:
            password = _temporary_password()

    with transaction.atomic():
        user.set_password(password)   # Argon2 hash, the clear text is not saved anywhere
        user.save(update_fields=['password'])
        Token.objects.filter(user=user).delete()

    return Response({
        'patient_id': patient.patient_id,
        'email': user.username,
        'temporary_password': password,
        'detail': 'Temporary password created. Give it to the patient: it is shown only now.',
    })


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
    password = str(data.get('password', ''))

    # Week 14 - Rostislav: name, email and date of birth are checked by _patient_fields
    # (the same rules as the administrator's edit of a patient)
    values, error = _patient_fields(data)
    if error:
        return Response({'detail': error}, status=400)
    full_name, email, birth_date = values['full_name'], values['email'], values['birth_date']

    country, full_phone, phone_error = _parse_phone(data.get('phone_country'), data.get('phone'))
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

    if _email_taken(email):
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
    return Response({'token': token.key, 'email': user.username, 'role': 'patient',
                     'expires_at': expires_at(token)}, status=201)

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
        # Week 14 - Rostislav: professional information
        'experience_years': d.experience_years,
        'education': d.education,
        'languages': d.languages,
        'biography': d.biography,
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

# Week 14 - Rostislav: professional information of a doctor (all fields optional).
# Only the fields that are in the request are returned, so a PATCH without them changes nothing;
# an empty value clears the field.
DOCTOR_PROFILE_TEXT_LIMITS = {'education': 200, 'languages': 200, 'biography': 2000}


def _doctor_profile_fields(data):
    """Returns (fields, None) or (None, error response)."""
    fields = {}
    if 'experience_years' in data:
        raw = str(data.get('experience_years') if data.get('experience_years') is not None else '').strip()
        if raw == '':
            fields['experience_years'] = None
        elif raw.isdigit() and int(raw) <= 70:
            fields['experience_years'] = int(raw)
        else:
            return None, Response({'detail': 'Years of experience must be a whole number from 0 to 70.'}, status=400)
    for name, limit in DOCTOR_PROFILE_TEXT_LIMITS.items():
        if name in data:
            value = str(data.get(name) or '').strip()
            if len(value) > limit:
                label = name.capitalize()
                return None, Response({'detail': f'{label} can have up to {limit} characters.'}, status=400)
            fields[name] = value or None
    return fields, None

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
    profile, error = _doctor_profile_fields(data)   # Week 14 - Rostislav
    if error:
        return error
    fields.update(profile)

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
    profile, error = _doctor_profile_fields(request.data)   # Week 14 - Rostislav
    if error:
        return error
    fields.update(profile)

    try:
        with transaction.atomic():
            doctor = Doctors.objects.select_for_update().filter(doctor_id=doctor_id).first()
            if doctor is None:
                return Response({'detail': 'Doctor not found'}, status=404)
            for name, value in fields.items():
                setattr(doctor, name, value)
            doctor.save(update_fields=list(fields))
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
    return Response({'token': token.key, 'email': user.username, 'role': get_role(user),
                     'expires_at': expires_at(token)})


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
# Week 14 - Amina: the patient also edits the full name and the date of birth, with the same rules as at
# registration (_patient_fields). A field that is not in the request keeps its value. The email is the login
# and is NOT changed here (only the administrator can change it, see admin_patient_detail).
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
            return Response({'detail': 'Only a patient can edit the profile here.'}, status=403)
        values, error = _patient_fields({
            'full_name': request.data.get('full_name', patient.full_name),
            'email': patient.email,
            'birth_date': request.data.get('birth_date', patient.birth_date.isoformat()),
        })
        if error:
            return Response({'detail': error}, status=400)
        values.pop('email')
        country, full_phone, phone_error = _parse_phone(
            request.data.get('phone_country', patient.phone_country.country_code),
            request.data.get('phone', patient.phone[len(patient.phone_country.dial_code) + 1:]))
        if phone_error:
            return Response({'detail': phone_error}, status=400)
        if Patients.objects.filter(phone=full_phone).exclude(patient_id=patient.patient_id).exists():
            return Response({'detail': 'This phone number is already registered.'}, status=400)
        try:
            with transaction.atomic():
                Patients.objects.filter(patient_id=patient.patient_id).update(
                    phone_country=country, phone=full_phone, **values)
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
            {'detail': 'This appointment is no longer active, has already started or does not belong to you.'},
            status=409
        )

    return Response({
        'appointment_id': appointment_id,
        'status': 'cancelled',
        'detail': 'Your appointment was cancelled.'
    })

# Week 14 - Rostislav: the patient changes the reason for the visit of his OWN appointment,
# only while it is booked and still in the future. The database trigger writes the change
# to the change history ("Reason edited"), with the patient's email as the author.
@api_view(['POST'])
@role_required('patient')
def edit_my_appointment_reason(request):
    try:
        appointment_id = int(request.data.get('appointment_id'))
    except (TypeError, ValueError):
        return Response({'detail': 'Choose a valid appointment.'}, status=400)

    reason = str(request.data.get('reason') or '').strip() or None
    if reason and len(reason) > 1000:
        return Response({'detail': 'The visit reason must be 1000 characters or fewer.'}, status=400)

    # one UPDATE checks everything: own appointment (by the email of the logged-in user), booked, in the future
    with connection.cursor() as cursor:
        cursor.execute("""
            UPDATE appointments a
            SET reason = %s
            FROM patients p, time_slots t
            WHERE a.appointment_id = %s
              AND a.status = 'booked'
              AND p.patient_id = a.patient_id AND p.email = %s
              AND t.slot_id = a.slot_id AND t.slot_date + t.start_time > clinic_now()
            RETURNING a.appointment_id
        """, [reason, appointment_id, request.user.username])
        updated = cursor.fetchone()
    if updated is None:
        return Response({'detail': 'Only your own future booked appointment can be changed.'}, status=409)

    return Response({'appointment_id': appointment_id, 'reason': reason,
                     'detail': 'The reason for the visit was saved.'})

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

# ---- Administrator: doctor's weekly schedule (Week 14 - Rostislav) -----------------------------
# One working period and an optional lunch break per weekday (table weekly_schedules).
# A day off = is_active false (the site never deletes rows). After saving, the doctor's future FREE slots
# are made again from the new schedule by the DB function apply_doctor_schedule (database/06_week14_schedule.sql).

WEEKDAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')


def _parse_time(value):
    """'09:00' -> time(9, 0); empty or wrong -> None."""
    try:
        return time.fromisoformat(str(value or '').strip())
    except ValueError:
        return None


def _minutes(t):
    return t.hour * 60 + t.minute


def _hhmm(t):
    return t.strftime('%H:%M') if t else None


def _schedule_days(doctor_id):
    """All 7 weekdays, a day off has is_working = false."""
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT day_of_week, start_time, end_time, lunch_start, lunch_end
            FROM weekly_schedules
            WHERE doctor_id = %s AND is_active
        """, [doctor_id])
        rows = {row[0]: row[1:] for row in cursor.fetchall()}
    days = []
    for number, name in enumerate(WEEKDAYS, start=1):
        start, end, lunch_start, lunch_end = rows.get(number, (None, None, None, None))
        days.append({'day_of_week': number, 'name': name, 'is_working': number in rows,
                     'start_time': _hhmm(start), 'end_time': _hhmm(end),
                     'lunch_start': _hhmm(lunch_start), 'lunch_end': _hhmm(lunch_end)})
    return days


def _booked_outside_schedule(doctor_id):
    """Future booked appointments of the doctor that are outside the working hours (to be moved by the admin)."""
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT a.appointment_id, p.full_name AS patient_name, t.slot_date, t.start_time, t.end_time
            FROM appointments a
            JOIN time_slots t ON t.slot_id = a.slot_id
            JOIN patients p   ON p.patient_id = a.patient_id
            WHERE t.doctor_id = %s
              AND a.status = 'booked'
              AND t.slot_date + t.start_time > clinic_now()
              AND NOT slot_fits_schedule(t.doctor_id, t.slot_date, t.start_time, t.end_time)
            ORDER BY t.slot_date, t.start_time
        """, [doctor_id])
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _parse_schedule_day(item):
    """One day from the form -> (day_of_week, None for a day off or (start, end, lunch_start, lunch_end), error)."""
    if not isinstance(item, dict):
        return None, None, 'Send the schedule as a list of days.'
    try:
        number = int(item.get('day_of_week'))
    except (TypeError, ValueError):
        number = 0
    if not 1 <= number <= 7:
        return None, None, 'day_of_week must be 1 (Monday) ... 7 (Sunday).'
    if not item.get('is_working'):
        return number, None, None

    name = WEEKDAYS[number - 1]
    start, end = _parse_time(item.get('start_time')), _parse_time(item.get('end_time'))
    if start is None or end is None:
        return number, None, f'{name}: enter the start and the end of the working day.'
    if _minutes(end) - _minutes(start) < DEFAULT_SLOT_MINUTES:
        return number, None, (f'{name}: the working day must end at least {DEFAULT_SLOT_MINUTES} minutes '
                              f'after it starts.')

    raw_lunch_start, raw_lunch_end = item.get('lunch_start'), item.get('lunch_end')
    if not raw_lunch_start and not raw_lunch_end:
        return number, (start, end, None, None), None
    lunch_start, lunch_end = _parse_time(raw_lunch_start), _parse_time(raw_lunch_end)
    if lunch_start is None or lunch_end is None:
        return number, None, f'{name}: enter both the start and the end of the lunch break, or leave both empty.'
    if lunch_end <= lunch_start or lunch_start < start or lunch_end > end:
        return number, None, f'{name}: the lunch break must be inside the working day.'
    return number, (start, end, lunch_start, lunch_end), None


@api_view(['GET', 'PUT'])
@role_required('admin')
def doctor_schedule(request, doctor_id):
    doctor = Doctors.objects.filter(doctor_id=doctor_id).first()
    if doctor is None:
        return Response({'detail': 'Doctor not found.'}, status=404)

    if request.method == 'GET':
        return Response({'doctor_id': doctor_id, 'full_name': doctor.full_name,
                         'days': _schedule_days(doctor_id),
                         'booked_outside': _booked_outside_schedule(doctor_id)})

    items = request.data.get('days')
    if not isinstance(items, list) or len(items) != 7:
        return Response({'detail': 'Send all 7 days of the week.'}, status=400)
    days = {}
    for item in items:
        number, value, error = _parse_schedule_day(item)
        if error:
            return Response({'detail': error}, status=400)
        days[number] = value
    if len(days) != 7:
        return Response({'detail': 'Every day of the week must be sent once.'}, status=400)
    if all(value is None for value in days.values()):
        return Response({'detail': 'The doctor must work at least one day a week. '
                                   'To stop all appointments, deactivate the doctor.'}, status=400)

    with transaction.atomic():
        with connection.cursor() as cursor:
            # the same lock as booking and deactivation: nobody books this doctor while the slots are rebuilt
            cursor.execute('SELECT doctor_id FROM doctors WHERE doctor_id = %s FOR UPDATE', [doctor_id])
            for number, value in days.items():
                if value is None:
                    cursor.execute("""
                        UPDATE weekly_schedules SET is_active = false
                        WHERE doctor_id = %s AND day_of_week = %s
                    """, [doctor_id, number])
                else:
                    cursor.execute("""
                        INSERT INTO weekly_schedules
                            (doctor_id, day_of_week, start_time, end_time, lunch_start, lunch_end, is_active)
                        VALUES (%s, %s, %s, %s, %s, %s, true)
                        ON CONFLICT (doctor_id, day_of_week) DO UPDATE
                        SET start_time = EXCLUDED.start_time, end_time = EXCLUDED.end_time,
                            lunch_start = EXCLUDED.lunch_start, lunch_end = EXCLUDED.lunch_end, is_active = true
                    """, [doctor_id, number, *value])
            cursor.execute('SELECT apply_doctor_schedule(%s, %s, %s)',
                           [doctor_id, DEFAULT_SLOT_DAYS_AHEAD, DEFAULT_SLOT_MINUTES])

    booked_outside = _booked_outside_schedule(doctor_id)
    detail = f'Schedule saved. Free times for the next {DEFAULT_SLOT_DAYS_AHEAD} days were updated.'
    if booked_outside:
        detail += (f' {len(booked_outside)} booked appointment(s) are outside the new hours: '
                   'move them on the Appointments tab.')
    return Response({'doctor_id': doctor_id, 'full_name': doctor.full_name, 'detail': detail,
                     'days': _schedule_days(doctor_id), 'booked_outside': booked_outside})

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
                      AND t.slot_date + t.start_time > clinic_now()   -- Week 14: not a past visit
                """, [appointment_id])
                old = cursor.fetchone()
                if old is None:
                    return Response({'detail': 'This appointment is no longer active or has already started.'},
                                    status=404)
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
# Week 14 - Rostislav: search. Before, only by the appointment number (seen only on this page);
# now also by patient (name, email, phone), doctor, specialty, type of change and visit date.
# All filters can be combined; an empty filter is not used.
AUDIT_ACTIONS = ('created', 'status_changed', 'slot_changed', 'rebooking_changed', 'reason_changed')


def _whole_number(value):
    """'12' -> 12; anything else -> None."""
    value = str(value or '').strip()
    return int(value) if value.isdigit() else None


@api_view(['GET'])
@role_required('admin')
def admin_audit_log(request):
    params = request.query_params
    where, values = [], []

    raw_id = params.get('appointment_id')
    if raw_id:
        appointment_id = _whole_number(raw_id)
        if appointment_id is None:
            return Response({'detail': 'appointment_id must be a number.'}, status=400)
        where.append('h.appointment_id = %s')
        values.append(appointment_id)

    # One text field: patient name, email or phone, doctor name, or the appointment number.
    # "#15" = only appointment 15; a plain "15" is also tried as a part of a phone.
    query = str(params.get('q', '')).strip()
    if query.startswith('#') and _whole_number(query[1:]) is not None:
        where.append('h.appointment_id = %s')
        values.append(_whole_number(query[1:]))
    elif query:
        like = '%' + query + '%'
        parts = ['p.full_name ILIKE %s', 'p.email ILIKE %s', 'd.full_name ILIKE %s']
        part_values = [like, like, like]
        digits = re.sub(r'\D', '', query)
        if len(digits) >= 3:
            parts.append('p.phone LIKE %s')
            part_values.append('%' + digits + '%')
        number = _whole_number(query)
        if number is not None:
            parts.append('h.appointment_id = %s')
            part_values.append(number)
        where.append('(' + ' OR '.join(parts) + ')')
        values += part_values

    # the doctor of the history row itself: after a move to another doctor the rows of one appointment differ
    for name, column in (('doctor_id', 'd.doctor_id'), ('specialty_id', 'd.specialty_id')):
        raw = params.get(name)
        if raw:
            number = _whole_number(raw)
            if number is None:
                return Response({'detail': f'{name} must be a number.'}, status=400)
            where.append(f'{column} = %s')
            values.append(number)

    action = params.get('action')
    if action:
        if action not in AUDIT_ACTIONS:
            return Response({'detail': 'Unknown type of change.'}, status=400)
        where.append('h.action = %s')
        values.append(action)

    # visit date (the date of the appointment), not the date of the change
    dates = {}
    for name in ('date_from', 'date_to'):
        raw = params.get(name)
        if raw:
            try:
                dates[name] = date.fromisoformat(str(raw))
            except ValueError:
                return Response({'detail': f'{name} must be a date (YYYY-MM-DD).'}, status=400)
    if 'date_from' in dates and 'date_to' in dates and dates['date_from'] > dates['date_to']:
        return Response({'detail': '"Date from" must not be later than "date to".'}, status=400)
    if 'date_from' in dates:
        where.append('h.slot_date >= %s')
        values.append(dates['date_from'])
    if 'date_to' in dates:
        where.append('h.slot_date <= %s')
        values.append(dates['date_to'])

    where_sql = ('WHERE ' + ' AND '.join(where)) if where else ''
    with connection.cursor() as cursor:
        cursor.execute(f"""
            SELECT h.audit_id, h.appointment_id, h.action, h.old_status, h.new_status,
                   h.old_rebooking, h.new_rebooking, h.changed_by, h.db_user, h.changed_at,
                   h.patient_name, h.doctor_name, h.slot_date, h.start_time,
                   h.old_slot_date, h.old_start_time,
                   p.email AS patient_email, p.phone AS patient_phone, s.name AS specialty
            FROM v_appointment_history h
            JOIN appointment_audit aa ON aa.audit_id = h.audit_id
            JOIN time_slots t         ON t.slot_id = aa.new_slot_id
            JOIN doctors d            ON d.doctor_id = t.doctor_id
            JOIN specialties s        ON s.specialty_id = d.specialty_id
            JOIN appointments a       ON a.appointment_id = h.appointment_id
            JOIN patients p           ON p.patient_id = a.patient_id
            {where_sql}
            ORDER BY h.changed_at DESC, h.audit_id DESC
            LIMIT 200
        """, values)
        columns = [column[0] for column in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    return Response(rows)
