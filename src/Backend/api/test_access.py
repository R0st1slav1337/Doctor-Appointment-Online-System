"""Week 12 - Amina: access tests (architecture & security).

1. AccessMatrixTests - every protected endpoint: no token -> 401, wrong role -> 403, user without a role -> 403,
   bad or expired token -> 401. Only the DENIED cases are called, so the clinic tables are not needed.
2. OwnDataTests - "a patient (doctor) can touch only his own data" on the REAL schema: the test database gets
   database/01_schema.sql, 02_functions_views.sql and 04_seed.sql, then patient B really tries to cancel,
   move, confirm or read patient A's appointment, and doctor 2 tries to close doctor 1's visit.
   Each "foreign" case is checked twice: the answer code AND that the data in the database did not change.
   A positive case next to it (the owner can do it) shows that the test is not empty.
"""
import re
from datetime import timedelta
from pathlib import Path

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .roles import ROLES

ROOT_DIR = Path(__file__).resolve().parents[3]
DATABASE_DIR = ROOT_DIR / 'database'
SEED_DIR = ROOT_DIR / 'seed'

# endpoint -> roles that may use it. Everybody else: 403; without login: 401.
PROTECTED = [
    ('post', '/api/appointments/', {'patient'}),
    ('get', '/api/me/appointments/', {'patient'}),
    ('post', '/api/me/appointments/cancel/', {'patient'}),
    ('post', '/api/me/appointments/reason/', {'patient'}),
    ('post', '/api/me/appointments/reschedule/', {'patient'}),
    ('post', '/api/me/appointments/rebooking/', {'patient'}),
    ('get', '/api/me/notifications/', {'patient'}),
    ('post', '/api/me/notifications/1/read/', {'patient'}),
    ('post', '/api/me/appointments/alternative/', {'patient'}),
    ('post', '/api/me/reviews/', {'patient'}),
    ('get', '/api/reports/doctor-load/download/', {'admin', 'manager'}),
    ('get', '/api/admin/appointments/', {'admin'}),
    ('post', '/api/admin/appointments/', {'admin'}),
    ('get', '/api/admin/audit/', {'admin'}),
    ('get', '/api/admin/patients/', {'admin'}),
    ('get', '/api/admin/patients/1/', {'admin'}),
    ('patch', '/api/admin/patients/1/', {'admin'}),
    ('post', '/api/admin/patients/1/reset-password/', {'admin'}),
    ('post', '/api/admin/appointments/book/', {'admin'}),
    ('get', '/api/admin/doctors/', {'admin'}),
    ('patch', '/api/admin/doctors/1/', {'admin'}),
    ('post', '/api/admin/doctors/', {'admin'}),
    ('post', '/api/admin/doctors/1/deactivate/', {'admin'}),
    ('post', '/api/admin/doctors/1/activate/', {'admin'}),
    ('get', '/api/admin/doctors/1/schedule/', {'admin'}),
    ('put', '/api/admin/doctors/1/schedule/', {'admin'}),
    ('post', '/api/admin/appointments/reschedule/', {'admin'}),
    ('get', '/api/specialties/', {'admin'}),
    ('get', '/api/admin/leave/', {'admin'}),
    ('post', '/api/admin/leave/review/', {'admin'}),
    ('get', '/api/reports/doctor-load/', {'admin', 'manager'}),
    ('get', '/api/reports/doctors/', {'admin', 'manager'}),
    ('get', '/api/doctor/today/', {'doctor'}),
    ('post', '/api/doctor/appointments/mark/', {'doctor'}),
    ('get', '/api/doctor/leave/', {'doctor'}),
    ('post', '/api/doctor/leave/', {'doctor'}),
    ('get', '/api/doctor/day/', {'doctor'}),
]
# open for every logged-in user, but never for a visitor
LOGIN_ONLY = [
    ('get', '/api/me/', None),
    ('get', '/api/me/profile/', None),
    ('patch', '/api/me/profile/', None),
    ('post', '/api/me/password/', None),
    ('post', '/api/logout/', None),
]

# open for everybody, no login (the list of doctors and free slots, login, registration)
PUBLIC = [
    ('get', '/api/doctors/'),
    ('get', '/api/free-slots/'),
    ('get', '/api/phone-countries/'),
    ('post', '/api/login/'),
    ('post', '/api/register/'),
]


def all_api_endpoints():
    """Every (method, url) the API really has, read from api/urls.py. <int:...> becomes 1."""
    from . import urls
    endpoints = []
    for pattern in urls.urlpatterns:
        url = '/api/' + re.sub(r'<int:\w+>', '1', str(pattern.pattern))
        methods = [m for m in pattern.callback.cls.http_method_names if m != 'options']
        endpoints += [(method, url) for method in methods]
    return endpoints


def make_user(email, role=None, password='Str0ng-Pass-77'):
    user = User.objects.create_user(username=email, email=email, password=password)
    if role:
        user.groups.add(Group.objects.get_or_create(name=role)[0])
    return user


def client_with(token_key=None):
    client = APIClient()
    if token_key:
        client.credentials(HTTP_AUTHORIZATION='Token ' + token_key)
    return client


class AccessMatrixTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.tokens = {role: Token.objects.create(user=make_user(f'{role}@test.local', role)).key for role in ROLES}
        cls.no_role_token = Token.objects.create(user=make_user('norole@test.local')).key

    def setUp(self):
        cache.clear()

    def test_visitor_without_token_gets_401_everywhere(self):
        for method, url, _ in PROTECTED + LOGIN_ONLY:
            response = getattr(client_with(), method)(url, {}, format='json')
            self.assertEqual(response.status_code, 401, f'{method.upper()} {url}')

    def test_wrong_role_gets_403(self):
        for method, url, allowed in PROTECTED:
            for role in set(ROLES) - allowed:
                response = getattr(client_with(self.tokens[role]), method)(url, {}, format='json')
                self.assertEqual(response.status_code, 403, f'{role}: {method.upper()} {url}')

    def test_user_without_role_gets_403(self):
        for method, url, _ in PROTECTED:
            response = getattr(client_with(self.no_role_token), method)(url, {}, format='json')
            self.assertEqual(response.status_code, 403, f'{method.upper()} {url}')

    # Week 14 - Amina: an unknown address gives JSON, not an HTML page (tests run with DEBUG=False, like Render)
    def test_unknown_address_gives_json_404(self):
        response = client_with().get('/api/no-such-page/')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertIn('detail', response.json())

    # Week 13 - Amina: nobody can add an endpoint and forget about access rules
    def test_every_endpoint_is_in_the_access_lists(self):
        listed = {(m, u) for m, u, _ in PROTECTED + LOGIN_ONLY} | set(PUBLIC)
        missing = [f'{m.upper()} {u}' for m, u in all_api_endpoints() if (m, u) not in listed]
        self.assertEqual(missing, [], 'add these endpoints to PROTECTED, LOGIN_ONLY or PUBLIC in test_access.py')

    def test_every_non_public_endpoint_needs_login(self):
        for method, url in all_api_endpoints():
            if (method, url) in PUBLIC:
                continue
            response = getattr(client_with(), method)(url, {}, format='json')
            self.assertEqual(response.status_code, 401, f'{method.upper()} {url}')

    def test_made_up_token_gets_401(self):
        for method, url, _ in PROTECTED + LOGIN_ONLY:
            response = getattr(client_with('0' * 40), method)(url, {}, format='json')
            self.assertEqual(response.status_code, 401, f'{method.upper()} {url}')


class TokenExpiryTests(TestCase):
    """The login token is valid for TOKEN_TTL_HOURS (24 by default)."""

    def setUp(self):
        cache.clear()
        self.user = make_user('p@test.local', 'patient')
        self.token = Token.objects.create(user=self.user)

    def age_token(self, hours):
        Token.objects.filter(pk=self.token.pk).update(created=timezone.now() - timedelta(hours=hours))

    def test_fresh_token_works(self):
        self.age_token(23)
        self.assertEqual(client_with(self.token.key).get('/api/me/').status_code, 200)

    def test_expired_token_gets_401_and_is_deleted(self):
        self.age_token(25)
        response = client_with(self.token.key).get('/api/me/')
        self.assertEqual(response.status_code, 401)
        self.assertIn('expired', str(response.data['detail']))
        self.assertFalse(Token.objects.filter(key=self.token.key).exists())

    @override_settings(TOKEN_TTL_HOURS=1)
    def test_lifetime_comes_from_settings(self):
        self.age_token(2)
        self.assertEqual(client_with(self.token.key).get('/api/me/').status_code, 401)

    def test_login_replaces_expired_token_and_returns_expiry(self):
        self.age_token(25)
        response = APIClient().post('/api/login/', {'email': 'p@test.local', 'password': 'Str0ng-Pass-77'},
                                    format='json')
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.data['token'], self.token.key)
        self.assertIn('expires_at', response.data)
        self.assertEqual(client_with(response.data['token']).get('/api/me/').status_code, 200)

    def test_login_keeps_valid_token(self):
        response = APIClient().post('/api/login/', {'email': 'p@test.local', 'password': 'Str0ng-Pass-77'},
                                    format='json')
        self.assertEqual(response.data['token'], self.token.key)

    def test_blocked_login_tells_when_to_retry(self):
        client = APIClient()
        for _ in range(5):
            client.post('/api/login/', {'email': 'p@test.local', 'password': 'wrong'}, format='json')
        response = client.post('/api/login/', {'email': 'p@test.local', 'password': 'wrong'}, format='json')
        self.assertEqual(response.status_code, 429)
        self.assertTrue(int(response['Retry-After']) > 0)   # the login page shows these seconds


class OwnDataTests(TestCase):
    """Real clinic schema in the test database. Everything is rolled back after the class."""

    @classmethod
    def setUpTestData(cls):
        with connection.cursor() as cursor:
            for path in (DATABASE_DIR / '01_schema.sql', DATABASE_DIR / '02_functions_views.sql',
                         SEED_DIR / '04_seed.sql',
                         DATABASE_DIR / '06_week14_schedule.sql', DATABASE_DIR / '07_week14_doctor_profiles.sql'):
                cursor.execute(path.read_text(encoding='utf-8-sig'))

            # two patients and two doctors from 04_seed.sql get login accounts
            cls.token_a = Token.objects.create(user=make_user('a@mail.test', 'patient')).key
            cls.token_b = Token.objects.create(user=make_user('b@mail.test', 'patient')).key
            cls.token_doc1 = Token.objects.create(user=make_user('a.nurtaeva@clinic.test', 'doctor')).key
            cls.token_doc2 = Token.objects.create(user=make_user('m.sadykov@clinic.test', 'doctor')).key
            cls.token_admin = Token.objects.create(user=make_user('admin@clinic.test', 'admin')).key

            cursor.execute("SELECT patient_id FROM patients WHERE email = 'a@mail.test'")
            cls.patient_a = cursor.fetchone()[0]
            cursor.execute("SELECT patient_id FROM patients WHERE email = 'b@mail.test'")
            cls.patient_b = cursor.fetchone()[0]

            # patient A: a future booking of doctor 1 ...
            cursor.execute("""
                SELECT slot_id FROM v_free_slots WHERE doctor_id = 1 ORDER BY slot_date, start_time LIMIT 2""")
            first_slot, second_slot = [row[0] for row in cursor.fetchall()]
            cursor.execute('SELECT book_appointment(%s, %s, %s)', [cls.patient_a, first_slot, 'private reason A'])
            cls.appointment_a = cursor.fetchone()[0]
            cls.free_slot_same_doctor = second_slot

            # ... and a finished visit of doctor 1 yesterday (for "mark completed")
            cursor.execute("""
                INSERT INTO time_slots(doctor_id, slot_date, start_time, end_time)
                VALUES (1, clinic_today() - 1, '06:00', '06:30') RETURNING slot_id""")
            past_slot = cursor.fetchone()[0]
            cursor.execute("""
                INSERT INTO appointments(patient_id, slot_id, status, reason)
                VALUES (%s, %s, 'booked', 'past visit') RETURNING appointment_id""", [cls.patient_a, past_slot])
            cls.past_visit_a = cursor.fetchone()[0]

    def setUp(self):
        cache.clear()

    def status_of(self, appointment_id):
        with connection.cursor() as cursor:
            cursor.execute('SELECT status, slot_id, rebooking_status FROM appointments WHERE appointment_id = %s',
                           [appointment_id])
            return cursor.fetchone()

    # --- patients -------------------------------------------------------------------------

    def test_patient_sees_only_own_appointments(self):
        rows_b = client_with(self.token_b).get('/api/me/appointments/').data
        ids_b = {row['appointment_id'] for row in rows_b}
        self.assertNotIn(self.appointment_a, ids_b)
        self.assertNotIn('private reason A', [row['reason'] for row in rows_b])
        ids_a = {row['appointment_id'] for row in client_with(self.token_a).get('/api/me/appointments/').data}
        self.assertIn(self.appointment_a, ids_a)

    def test_patient_cannot_cancel_foreign_appointment(self):
        before = self.status_of(self.appointment_a)
        response = client_with(self.token_b).post('/api/me/appointments/cancel/',
                                                  {'appointment_id': self.appointment_a}, format='json')
        self.assertIn(response.status_code, (404, 409))
        self.assertEqual(self.status_of(self.appointment_a), before)
        # the owner can
        response = client_with(self.token_a).post('/api/me/appointments/cancel/',
                                                  {'appointment_id': self.appointment_a}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.status_of(self.appointment_a)[0], 'cancelled')

    def test_patient_cannot_move_foreign_appointment(self):
        before = self.status_of(self.appointment_a)
        response = client_with(self.token_b).post('/api/me/appointments/reschedule/', {
            'appointment_id': self.appointment_a, 'new_slot_id': self.free_slot_same_doctor}, format='json')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.status_of(self.appointment_a), before)
        # the owner can
        response = client_with(self.token_a).post('/api/me/appointments/reschedule/', {
            'appointment_id': self.appointment_a, 'new_slot_id': self.free_slot_same_doctor}, format='json')
        self.assertEqual(response.status_code, 200)

    def test_patient_cannot_answer_foreign_rebooking(self):
        # patient A's appointment is waiting for A's decision (as after a doctor deactivation)
        with connection.cursor() as cursor:
            cursor.execute("""UPDATE appointments SET status = 'pending', rebooking_status = 'pending'
                              WHERE appointment_id = %s""", [self.appointment_a])
        for decision in ('approve', 'decline'):
            response = client_with(self.token_b).post('/api/me/appointments/rebooking/', {
                'appointment_id': self.appointment_a, 'decision': decision}, format='json')
            self.assertEqual(response.status_code, 404, decision)
        self.assertEqual(self.status_of(self.appointment_a)[0], 'pending')
        self.assertEqual(self.status_of(self.appointment_a)[2], 'pending')
        # the owner can
        response = client_with(self.token_a).post('/api/me/appointments/rebooking/', {
            'appointment_id': self.appointment_a, 'decision': 'approve'}, format='json')
        self.assertEqual(response.status_code, 200)

    def test_booking_ignores_patient_id_from_request(self):
        # B tries to book "for A" by sending A's id: the server takes the patient from the token
        response = client_with(self.token_b).post('/api/appointments/', {
            'slot_id': self.free_slot_same_doctor, 'patient_id': self.patient_a, 'reason': 'x'}, format='json')
        self.assertEqual(response.status_code, 201)
        with connection.cursor() as cursor:
            cursor.execute('SELECT patient_id FROM appointments WHERE appointment_id = %s',
                           [response.data['appointment_id']])
            self.assertEqual(cursor.fetchone()[0], self.patient_b)

    def test_profile_change_touches_only_own_record(self):
        with connection.cursor() as cursor:
            cursor.execute('SELECT phone FROM patients WHERE patient_id = %s', [self.patient_a])
            phone_a = cursor.fetchone()[0]
        response = client_with(self.token_b).patch('/api/me/profile/', {
            'patient_id': self.patient_a, 'phone_country': 'KZ', 'phone': '7017776655'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['contacts']['email'], 'b@mail.test')
        with connection.cursor() as cursor:
            cursor.execute('SELECT phone FROM patients WHERE patient_id = %s', [self.patient_a])
            self.assertEqual(cursor.fetchone()[0], phone_a)

    def test_patient_cannot_take_phone_of_another_patient(self):
        response = client_with(self.token_b).patch('/api/me/profile/', {
            'phone_country': 'KZ', 'phone': '7010000001'}, format='json')   # A's number from 04_seed.sql
        self.assertEqual(response.status_code, 400)

    # --- doctors --------------------------------------------------------------------------

    def test_doctor_cannot_close_visit_of_another_doctor(self):
        response = client_with(self.token_doc2).post('/api/doctor/appointments/mark/', {
            'appointment_id': self.past_visit_a, 'status': 'completed'}, format='json')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.status_of(self.past_visit_a)[0], 'booked')
        # the doctor of this visit can
        response = client_with(self.token_doc1).post('/api/doctor/appointments/mark/', {
            'appointment_id': self.past_visit_a, 'status': 'completed'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.status_of(self.past_visit_a)[0], 'completed')

    def test_doctor_sees_only_own_leave_requests(self):
        day = (timezone.localdate() + timedelta(days=60)).isoformat()
        created = client_with(self.token_doc1).post('/api/doctor/leave/', {
            'start_date': day, 'end_date': day, 'reason': 'vacation'}, format='json')
        self.assertIn(created.status_code, (200, 201))
        data = client_with(self.token_doc2).get('/api/doctor/leave/').data
        rows = data if isinstance(data, list) else data.get('requests', data.get('results', []))
        self.assertEqual([row for row in rows if str(row.get('start_date')) == day], [])


     # --- administrator (Week 13 - Rostislav) ------------------------------------------------

    def test_admin_moves_appointment_only_within_specialty(self):
        with connection.cursor() as cursor:
            # a second therapist (specialty 1, like doctor 1) with one free slot tomorrow
            cursor.execute("""
                INSERT INTO doctors(specialty_id, full_name, email, consultation_fee_kzt)
                VALUES (1, 'Dr. Second Therapist', 'second.therapist@clinic.test', 8000) RETURNING doctor_id""")
            therapist_2 = cursor.fetchone()[0]
            cursor.execute("""
                INSERT INTO time_slots(doctor_id, slot_date, start_time, end_time)
                VALUES (%s, clinic_today() + 1, '10:00', '10:30') RETURNING slot_id""", [therapist_2])
            therapist_2_slot = cursor.fetchone()[0]
            cursor.execute('SELECT slot_id FROM v_free_slots WHERE doctor_id = 2 LIMIT 1')   # cardiologist
            cardiologist_slot = cursor.fetchone()[0]

        admin = client_with(self.token_admin)
        url = '/api/admin/appointments/reschedule/'
        before = self.status_of(self.appointment_a)

        # another specialty: refused, nothing changed
        response = admin.post(url, {'appointment_id': self.appointment_a, 'new_slot_id': cardiologist_slot},
                              format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.status_of(self.appointment_a), before)

        # another doctor of the same specialty: allowed
        response = admin.post(url, {'appointment_id': self.appointment_a, 'new_slot_id': therapist_2_slot},
                              format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.status_of(self.appointment_a)[0], 'cancelled')
        self.assertEqual(self.status_of(response.data['appointment_id'])[:2], ('booked', therapist_2_slot))

    def test_admin_finds_patient_and_books_for_him(self):
        admin = client_with(self.token_admin)

        found = admin.get('/api/admin/patients/', {'q': 'Patient B'})
        self.assertEqual(found.status_code, 200)
        self.assertIn(self.patient_b, [row['patient_id'] for row in found.data])
        self.assertEqual(admin.get('/api/admin/patients/', {'q': 'B'}).status_code, 400)   # too short

        response = admin.post('/api/admin/appointments/book/', {
            'patient_id': self.patient_b, 'slot_id': self.free_slot_same_doctor, 'reason': 'called the clinic'},
            format='json')
        self.assertEqual(response.status_code, 201)
        with connection.cursor() as cursor:
            cursor.execute('SELECT patient_id, status FROM appointments WHERE appointment_id = %s',
                           [response.data['appointment_id']])
            self.assertEqual(cursor.fetchone(), (self.patient_b, 'booked'))

        # the same slot again: taken
        again = admin.post('/api/admin/appointments/book/', {
            'patient_id': self.patient_a, 'slot_id': self.free_slot_same_doctor}, format='json')
        self.assertEqual(again.status_code, 409)

    # --- administrator: patients (Week 14 - Rostislav) -----------------------------------------

    def test_admin_lists_and_opens_patients(self):
        admin = client_with(self.token_admin)
        listed = admin.get('/api/admin/patients/')   # without a search text: the first 50 patients
        self.assertEqual(listed.status_code, 200)
        self.assertIn(self.patient_a, [row['patient_id'] for row in listed.data])

        row = admin.get(f'/api/admin/patients/{self.patient_a}/').data
        self.assertEqual((row['phone_country'], row['phone_local']), ('KZ', '7010000001'))
        self.assertGreaterEqual(row['active_appointments'], 1)
        self.assertEqual(admin.get('/api/admin/patients/999999/').status_code, 404)

    def test_admin_edits_patient_and_login_follows_email(self):
        admin = client_with(self.token_admin)
        response = admin.patch(f'/api/admin/patients/{self.patient_b}/', {
            'full_name': 'Test Patient B Edited', 'email': 'b.new@mail.test',
            'phone_country': 'KZ', 'phone': '7019998877', 'birth_date': '1995-07-02'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['phone'], '+77019998877')

        # the email is the login: the account was renamed together with the patient row
        self.assertTrue(User.objects.filter(username='b.new@mail.test').exists())
        self.assertFalse(User.objects.filter(username='b@mail.test').exists())
        profile = client_with(self.token_b).get('/api/me/profile/')
        self.assertEqual(profile.data['contacts']['full_name'], 'Test Patient B Edited')

    def test_admin_edit_keeps_phone_and_email_unique(self):
        admin = client_with(self.token_admin)
        url = f'/api/admin/patients/{self.patient_b}/'
        same = {'full_name': 'Test Patient B', 'email': 'b@mail.test', 'phone_country': 'KZ',
                'phone': '7010000002', 'birth_date': '1995-07-02'}
        self.assertEqual(admin.patch(url, same, format='json').status_code, 200)   # own data again: fine

        for wrong in ({'phone': '7010000001'},                 # phone of patient A
                      {'email': 'a@mail.test'},                # email of patient A
                      {'email': 'a.nurtaeva@clinic.test'},     # email of a doctor
                      {'phone': '123'},                        # too short for Kazakhstan
                      {'birth_date': '2999-01-01'}):
            self.assertEqual(admin.patch(url, {**same, **wrong}, format='json').status_code, 400, wrong)


    # --- Week 14 - Amina: patient edits own profile, administrator resets a password ---------------

    def test_patient_edits_own_profile(self):
        client = client_with(self.token_b)
        response = client.patch('/api/me/profile/', {
            'full_name': 'Patient B Renamed', 'birth_date': '1990-03-04', 'email': 'hacker@mail.test',
            'phone_country': 'KZ', 'phone': '701 555 44 33'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        contacts = response.data['contacts']
        self.assertEqual((contacts['full_name'], str(contacts['birth_date']), contacts['phone']),
                         ('Patient B Renamed', '1990-03-04', '+77015554433'))
        self.assertEqual(contacts['email'], 'b@mail.test')   # the email (login) is not changed here

        # the same rules as at registration
        for wrong in ({'full_name': '   '}, {'full_name': 'x' * 121}, {'birth_date': '2999-01-01'},
                      {'birth_date': '1899-12-31'}, {'birth_date': 'yesterday'}, {'phone': '123'},
                      {'phone': '7010000001'}):   # the phone of patient A
            self.assertEqual(client.patch('/api/me/profile/', wrong, format='json').status_code, 400, wrong)
        # nothing was changed by the wrong requests
        self.assertEqual(client.get('/api/me/profile/').data['contacts']['full_name'], 'Patient B Renamed')

    def test_doctor_cannot_edit_patient_profile(self):
        response = client_with(self.token_doc1).patch('/api/me/profile/', {'full_name': 'X'}, format='json')
        self.assertEqual(response.status_code, 403)

    def test_admin_resets_patient_password(self):
        user_b = User.objects.get(username='b@mail.test')
        old_hash = user_b.password
        response = client_with(self.token_admin).post(f'/api/admin/patients/{self.patient_b}/reset-password/')
        self.assertEqual(response.status_code, 200, response.data)
        temporary = response.data['temporary_password']
        self.assertRegex(temporary, r'^[A-Za-z2-9]{4}-[A-Za-z2-9]{4}-[A-Za-z2-9]{4}$')

        user_b.refresh_from_db()
        self.assertNotEqual(user_b.password, old_hash)
        self.assertTrue(user_b.password.startswith('argon2'))   # only the hash is stored
        self.assertNotIn(temporary, user_b.password)
        # every device of the patient is logged out
        self.assertEqual(client_with(self.token_b).get('/api/me/profile/').status_code, 401)
        # the old password no longer works, the temporary one does
        self.assertEqual(APIClient().post('/api/login/', {'email': 'b@mail.test', 'password': 'Str0ng-Pass-77'},
                                          format='json').status_code, 401)
        login = APIClient().post('/api/login/', {'email': 'b@mail.test', 'password': temporary}, format='json')
        self.assertEqual(login.status_code, 200)
        # the patient sets an own password with the existing "change password"
        changed = client_with(login.data['token']).post('/api/me/password/', {
            'old_password': temporary, 'new_password': 'My-New-Pass-2026'}, format='json')
        self.assertEqual(changed.status_code, 200, changed.data)

        self.assertEqual(client_with(self.token_admin).post('/api/admin/patients/999999/reset-password/')
                         .status_code, 404)

    def test_admin_cannot_book_for_unknown_patient(self):
        response = client_with(self.token_admin).post('/api/admin/appointments/book/', {
            'patient_id': 999999, 'slot_id': self.free_slot_same_doctor}, format='json')
        self.assertEqual(response.status_code, 404)

    # --- change history (Week 13 - Amina) ------------------------------------------------------

    def history_of(self, appointment_id):
        with connection.cursor() as cursor:
            cursor.execute("""SELECT action, old_status, new_status, changed_by FROM appointment_audit
                              WHERE appointment_id = %s ORDER BY audit_id""", [appointment_id])
            return cursor.fetchall()

    def test_history_records_who_cancelled(self):
        client_with(self.token_a).post('/api/me/appointments/cancel/',
                                       {'appointment_id': self.appointment_a}, format='json')
        self.assertIn(('status_changed', 'booked', 'cancelled', 'a@mail.test'), self.history_of(self.appointment_a))

    def test_history_records_doctor_and_admin(self):
        client_with(self.token_doc1).post('/api/doctor/appointments/mark/', {
            'appointment_id': self.past_visit_a, 'status': 'completed'}, format='json')
        self.assertIn(('status_changed', 'booked', 'completed', 'a.nurtaeva@clinic.test'),
                      self.history_of(self.past_visit_a))
        response = client_with(self.token_admin).post('/api/admin/appointments/book/', {
            'patient_id': self.patient_b, 'slot_id': self.free_slot_same_doctor}, format='json')
        self.assertEqual(self.history_of(response.data['appointment_id'])[0][0::3],
                         ('created', 'admin@clinic.test'))

    def test_foreign_attempt_leaves_no_history(self):
        before = self.history_of(self.appointment_a)
        client_with(self.token_b).post('/api/me/appointments/cancel/',
                                       {'appointment_id': self.appointment_a}, format='json')
        self.assertEqual(self.history_of(self.appointment_a), before)

    def test_admin_sees_history_of_one_appointment(self):
        client_with(self.token_a).post('/api/me/appointments/cancel/',
                                       {'appointment_id': self.appointment_a}, format='json')
        response = client_with(self.token_admin).get('/api/admin/audit/',
                                                     {'appointment_id': self.appointment_a})
        self.assertEqual(response.status_code, 200)
        self.assertEqual({row['appointment_id'] for row in response.data}, {self.appointment_a})
        self.assertEqual([row['action'] for row in response.data][:2], ['status_changed', 'created'])
        self.assertEqual(response.data[0]['changed_by'], 'a@mail.test')
        self.assertEqual(client_with(self.token_admin).get('/api/admin/audit/', {'appointment_id': 'x'}).status_code,
                         400)
        
    # Week 14 - Rostislav: search in the change history by patient, doctor, type of change and visit date
    def test_admin_searches_history(self):
        admin = client_with(self.token_admin)

        def found(params):
            response = admin.get('/api/admin/audit/', params)
            self.assertEqual(response.status_code, 200)
            return {row['appointment_id'] for row in response.data}

        # one text field: patient name, phone digits, doctor name, appointment number
        self.assertIn(self.appointment_a, found({'q': 'test patient a'}))
        self.assertNotIn(self.appointment_a, found({'q': 'Test Patient B'}))
        self.assertIn(self.appointment_a, found({'q': '0000001'}))
        self.assertIn(self.appointment_a, found({'q': 'Nurtaeva'}))
        self.assertEqual(found({'q': f'#{self.appointment_a}'}), {self.appointment_a})

        # doctor and type of change
        self.assertIn(self.appointment_a, found({'doctor_id': 1, 'action': 'created'}))
        self.assertNotIn(self.appointment_a, found({'doctor_id': 2}))

        # visit date
        with connection.cursor() as cursor:
            cursor.execute("""SELECT t.slot_date FROM appointments a JOIN time_slots t ON t.slot_id = a.slot_id
                              WHERE a.appointment_id = %s""", [self.appointment_a])
            visit_day = cursor.fetchone()[0]
        self.assertIn(self.appointment_a, found({'date_from': str(visit_day), 'date_to': str(visit_day)}))
        self.assertNotIn(self.appointment_a, found({'date_to': str(visit_day - timedelta(days=1))}))

        # wrong filters
        for params in ({'doctor_id': 'x'}, {'action': 'deleted'}, {'date_from': '2026-13-01'},
                       {'date_from': '2026-12-10', 'date_to': '2026-12-01'}):
            self.assertEqual(admin.get('/api/admin/audit/', params).status_code, 400)


    def test_site_user_is_cleared_after_request(self):
        client_with(self.token_a).get('/api/me/appointments/')
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_setting('app.user', true)")
            self.assertIn(cursor.fetchone()[0], ('', None))

    # --- Week 14 - Rostislav: the patient edits the reason, the doctor looks at another day --------

    def test_patient_edits_reason_of_own_future_appointment(self):
        url = '/api/me/appointments/reason/'
        response = client_with(self.token_a).post(url, {'appointment_id': self.appointment_a,
                                                        'reason': 'new reason A'}, format='json')
        self.assertEqual(response.status_code, 200)
        with connection.cursor() as cursor:
            cursor.execute('SELECT reason FROM appointments WHERE appointment_id = %s', [self.appointment_a])
            self.assertEqual(cursor.fetchone()[0], 'new reason A')
        self.assertIn(('reason_changed', 'booked', 'booked', 'a@mail.test'), self.history_of(self.appointment_a))

        # someone else's appointment, a past visit, a too long text
        self.assertEqual(client_with(self.token_b).post(url, {'appointment_id': self.appointment_a, 'reason': 'x'},
                                                        format='json').status_code, 409)
        self.assertEqual(client_with(self.token_a).post(url, {'appointment_id': self.past_visit_a, 'reason': 'x'},
                                                        format='json').status_code, 409)
        self.assertEqual(client_with(self.token_a).post(url, {'appointment_id': self.appointment_a,
                                                              'reason': 'x' * 1001}, format='json').status_code, 400)

    def test_doctor_sees_appointments_of_chosen_day(self):
        with connection.cursor() as cursor:
            cursor.execute("""SELECT t.slot_date, clinic_today() FROM appointments a
                              JOIN time_slots t ON t.slot_id = a.slot_id WHERE a.appointment_id = %s""",
                           [self.appointment_a])
            visit_day, today = cursor.fetchone()

        doctor_1 = client_with(self.token_doc1)
        response = doctor_1.get('/api/doctor/day/', {'date': str(visit_day)})
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.appointment_a, [row['appointment_id'] for row in response.data['appointments']])

        # without a date: tomorrow
        self.assertEqual(doctor_1.get('/api/doctor/day/').data['date'], today + timedelta(days=1))
        self.assertEqual(doctor_1.get('/api/doctor/day/', {'date': '29.11.2026'}).status_code, 400)

        # another doctor does not see it
        other = client_with(self.token_doc2).get('/api/doctor/day/', {'date': str(visit_day)})
        self.assertNotIn(self.appointment_a, [row['appointment_id'] for row in other.data['appointments']])

    # --- Week 14 - Rostislav: the administrator changes a doctor's weekly schedule ----------------

    def schedule_body(self, changes):
        """Doctor 1's schedule from the seed (Mon-Fri 09:00-18:00, lunch 13:00-14:00) with some days changed."""
        days = []
        for number in range(1, 8):
            day = {'day_of_week': number, 'is_working': number <= 5, 'start_time': '09:00', 'end_time': '18:00',
                   'lunch_start': '13:00', 'lunch_end': '14:00'}
            day.update(changes.get(number, {}))
            days.append(day)
        return {'days': days}

    def test_admin_reads_schedule(self):
        response = client_with(self.token_admin).get('/api/admin/doctors/1/schedule/')
        self.assertEqual(response.status_code, 200)
        monday, sunday = response.data['days'][0], response.data['days'][6]
        self.assertEqual((monday['is_working'], monday['start_time'], monday['lunch_end']), (True, '09:00', '14:00'))
        self.assertFalse(sunday['is_working'])
        self.assertEqual(client_with(self.token_admin).get('/api/admin/doctors/999999/schedule/').status_code, 404)

    def test_new_schedule_rebuilds_free_slots_and_keeps_bookings(self):
        with connection.cursor() as cursor:
            cursor.execute("""SELECT EXTRACT(ISODOW FROM t.slot_date)::int FROM appointments a
                              JOIN time_slots t ON t.slot_id = a.slot_id WHERE a.appointment_id = %s""",
                           [self.appointment_a])
            booked_weekday = cursor.fetchone()[0]

        # the weekday of patient A's booking becomes a day off, Saturday becomes a short working day
        response = client_with(self.token_admin).put('/api/admin/doctors/1/schedule/', self.schedule_body({
            booked_weekday: {'is_working': False},
            6: {'is_working': True, 'start_time': '10:00', 'end_time': '12:00', 'lunch_start': '', 'lunch_end': ''},
        }), format='json')
        self.assertEqual(response.status_code, 200, response.data)

        # the booking is kept and reported to the administrator
        self.assertEqual(self.status_of(self.appointment_a)[0], 'booked')
        self.assertIn(self.appointment_a, [row['appointment_id'] for row in response.data['booked_outside']])

        with connection.cursor() as cursor:
            # no free slots of doctor 1 on the day off any more (from tomorrow: today's slots are not rebuilt,
            # so the test does not depend on which weekday it runs)
            cursor.execute("""SELECT count(*) FROM v_free_slots
                              WHERE doctor_id = 1 AND EXTRACT(ISODOW FROM slot_date) = %s
                                AND slot_date > clinic_today()""", [booked_weekday])
            self.assertEqual(cursor.fetchone()[0], 0)
            # Saturday: 10:00-12:00 = 4 slots of 30 minutes per Saturday in the next 14 days
            cursor.execute("""SELECT DISTINCT start_time::text FROM v_free_slots
                              WHERE doctor_id = 1 AND EXTRACT(ISODOW FROM slot_date) = 6 ORDER BY 1""")
            self.assertEqual([row[0] for row in cursor.fetchall()], ['10:00:00', '10:30:00', '11:00:00', '11:30:00'])

    def test_wrong_schedule_is_rejected(self):
        admin = client_with(self.token_admin)
        url = '/api/admin/doctors/1/schedule/'
        for changes in ({1: {'start_time': '18:00', 'end_time': '09:00'}},              # end before start
                        {1: {'start_time': '09:00', 'end_time': '09:15'}},              # shorter than one slot
                        {1: {'lunch_start': '08:00', 'lunch_end': '09:30'}},            # lunch outside the day
                        {1: {'lunch_start': '13:00', 'lunch_end': ''}},                 # only half of the lunch
                        {n: {'is_working': False} for n in range(1, 8)}):              # no working day at all
            self.assertEqual(admin.put(url, self.schedule_body(changes), format='json').status_code, 400, changes)
        self.assertEqual(admin.put(url, {'days': []}, format='json').status_code, 400)

    # --- Week 14 - Rostislav: doctor's professional information in the database -----------------

    def test_public_doctors_list_has_profile_from_database(self):
        doctors = {d['email']: d for d in client_with().get('/api/doctors/').data}
        nurtaeva = doctors['a.nurtaeva@clinic.test']
        self.assertEqual((nurtaeva['experience_years'], nurtaeva['languages']), (12, 'Kazakh, Russian, English'))
        self.assertEqual(nurtaeva['education'], 'Kazakh National Medical University')
        self.assertTrue(nurtaeva['biography'])

    def test_admin_edits_doctor_profile(self):
        admin = client_with(self.token_admin)
        card = {'full_name': 'Dr. Aigerim Nurtaeva', 'specialty_id': 1, 'room_number': '101',
                'consultation_fee_kzt': 8000}

        response = admin.patch('/api/admin/doctors/1/', {**card, 'experience_years': 13, 'education': 'KazNMU',
                                                         'languages': 'Kazakh, English', 'biography': ''},
                               format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((response.data['experience_years'], response.data['biography']), (13, None))

        # a PATCH without the profile fields keeps them
        self.assertEqual(admin.patch('/api/admin/doctors/1/', card, format='json').data['education'], 'KazNMU')

        for wrong in ({'experience_years': -1}, {'experience_years': 71}, {'experience_years': 'ten'},
                      {'biography': 'x' * 2001}, {'languages': 'x' * 201}):
            self.assertEqual(admin.patch('/api/admin/doctors/1/', {**card, **wrong}, format='json').status_code,
                             400, wrong)

    # --- Week 14 - Rostislav: a visit that has already started cannot be cancelled or moved -------

    def test_past_visit_cannot_be_cancelled_or_moved(self):
        # patient: cancel and reschedule of yesterday's booked visit
        self.assertEqual(client_with(self.token_a).post('/api/me/appointments/cancel/',
                         {'appointment_id': self.past_visit_a}, format='json').status_code, 409)
        self.assertNotEqual(client_with(self.token_a).post('/api/me/appointments/reschedule/', {
            'appointment_id': self.past_visit_a, 'new_slot_id': self.free_slot_same_doctor},
            format='json').status_code, 200)
        # administrator: cancel, reschedule, and the "active appointments" list
        admin = client_with(self.token_admin)
        self.assertEqual(admin.post('/api/admin/appointments/', {'appointment_id': self.past_visit_a},
                                    format='json').status_code, 409)
        self.assertEqual(admin.post('/api/admin/appointments/reschedule/', {
            'appointment_id': self.past_visit_a, 'new_slot_id': self.free_slot_same_doctor},
            format='json').status_code, 404)
        active = [row['appointment_id'] for row in admin.get('/api/admin/appointments/').data]
        self.assertNotIn(self.past_visit_a, active)
        self.assertIn(self.appointment_a, active)
        self.assertEqual(self.status_of(self.past_visit_a)[0], 'booked')   # still waiting for the doctor

        # the future appointment can still be cancelled
        self.assertEqual(client_with(self.token_a).post('/api/me/appointments/cancel/',
                         {'appointment_id': self.appointment_a}, format='json').status_code, 200)
