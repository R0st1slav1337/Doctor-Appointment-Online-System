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

DATABASE_DIR = Path(__file__).resolve().parents[2] / 'database'

# endpoint -> roles that may use it. Everybody else: 403; without login: 401.
PROTECTED = [
    ('get', '/api/me/notifications/', {'patient'}),
    ('post', '/api/me/notifications/1/read/', {'patient'}),
    ('post', '/api/me/appointments/alternative/', {'patient'}),
    ('post', '/api/appointments/', {'patient'}),
    ('get', '/api/me/appointments/', {'patient'}),
    ('post', '/api/me/appointments/cancel/', {'patient'}),
    ('post', '/api/me/appointments/reschedule/', {'patient'}),
    ('post', '/api/me/appointments/rebooking/', {'patient'}),
    ('get', '/api/admin/appointments/', {'admin'}),
    ('post', '/api/admin/appointments/', {'admin'}),
    ('get', '/api/admin/audit/', {'admin'}),
    ('get', '/api/admin/patients/', {'admin'}),
    ('post', '/api/admin/appointments/book/', {'admin'}),
    ('get', '/api/admin/doctors/', {'admin'}),
    ('patch', '/api/admin/doctors/1/', {'admin'}),
    ('post', '/api/admin/doctors/', {'admin'}),
    ('post', '/api/admin/doctors/1/deactivate/', {'admin'}),
    ('post', '/api/admin/doctors/1/activate/', {'admin'}),
    ('post', '/api/admin/appointments/reschedule/', {'admin'}),
    ('get', '/api/specialties/', {'admin'}),
    ('get', '/api/admin/leave/', {'admin'}),
    ('post', '/api/admin/leave/review/', {'admin'}),
    ('get', '/api/reports/doctor-load/', {'admin', 'manager'}),
    ('get', '/api/reports/doctors/', {'admin', 'manager'}),
    ('get', '/api/reports/doctor-load/download/', {'admin', 'manager'}),
    ('post', '/api/me/reviews/', {'patient'}),
    ('get', '/api/doctor/today/', {'doctor'}),
    ('post', '/api/doctor/appointments/mark/', {'doctor'}),
    ('get', '/api/doctor/leave/', {'doctor'}),
    ('post', '/api/doctor/leave/', {'doctor'}),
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
            for name in ('01_schema.sql', '02_functions_views.sql', '04_seed.sql'):
                cursor.execute((DATABASE_DIR / name).read_text(encoding='utf-8-sig'))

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

    def test_site_user_is_cleared_after_request(self):
        client_with(self.token_a).get('/api/me/appointments/')
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_setting('app.user', true)")
            self.assertIn(cursor.fetchone()[0], ('', None))
