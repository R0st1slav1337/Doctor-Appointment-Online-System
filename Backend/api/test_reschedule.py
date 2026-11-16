"""Week 12 - Rostislav: API tests for rescheduling an appointment.
The clinic tables are not in the Django test database, so Patients and the DB cursor are mocked.
The DB function itself is tested in database/99_tests.sql."""
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import Group, User
from django.db import DatabaseError
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

URL = '/api/me/appointments/reschedule/'


def fake_connection(fetches, execute_effects=None):
    """Connection whose cursor returns the given fetchone() rows one after another."""
    cursor = MagicMock()
    cursor.fetchone.side_effect = fetches
    if execute_effects:
        cursor.execute.side_effect = execute_effects
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    return conn


class RescheduleAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for role in ('patient', 'doctor', 'admin', 'manager'):
            user = User.objects.create_user(username=f'{role}@test.local', password='Str0ng-Pass-77')
            user.groups.add(Group.objects.get_or_create(name=role)[0])
            Token.objects.create(user=user)

    def client_for(self, role=None):
        client = APIClient()
        if role:
            user = User.objects.get(username=f'{role}@test.local')
            client.credentials(HTTP_AUTHORIZATION='Token ' + user.auth_token.key)
        return client

    def post(self, data):
        return self.client_for('patient').post(URL, data, format='json')

    def test_1_visitor_gets_401(self):
        self.assertEqual(self.client_for().post(URL, {}).status_code, 401)

    def test_2_other_roles_get_403(self):
        for role in ('doctor', 'admin', 'manager'):
            self.assertEqual(self.client_for(role).post(URL, {}).status_code, 403, role)

    def test_3_invalid_data_gives_400(self):
        self.assertEqual(self.post({'appointment_id': 'x', 'new_slot_id': 5}).status_code, 400)

    @patch('api.views.Patients')
    def test_4_same_slot_and_other_doctor_are_refused(self, patients):
        patients.objects.filter.return_value.first.return_value = MagicMock(patient_id=3)
        # old appointment: slot 10 of doctor 7
        with patch('api.views.connection', fake_connection([(10, 7)])):
            self.assertEqual(self.post({'appointment_id': 1, 'new_slot_id': 10}).status_code, 400)
        with patch('api.views.connection', fake_connection([(10, 7), (8,)])):   # new slot of doctor 8
            response = self.post({'appointment_id': 1, 'new_slot_id': 20})
        self.assertEqual(response.status_code, 400)
        self.assertIn('same doctor', response.data['detail'])

    @patch('api.views.Patients')
    def test_5_reschedule_works_and_taken_slot_gives_409(self, patients):
        patients.objects.filter.return_value.first.return_value = MagicMock(patient_id=3)
        with patch('api.views.connection', fake_connection([(10, 7), (7,), (55,)])):
            response = self.post({'appointment_id': 1, 'new_slot_id': 20})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['appointment_id'], 55)

        pg_error = Exception('Slot 20 is already taken')
        pg_error.sqlstate = '23505'               # like the psycopg error: PostgreSQL code "slot taken"
        taken = DatabaseError('Slot 20 is already taken')
        taken.__cause__ = pg_error
        with patch('api.views.connection', fake_connection([(10, 7), (7,)], [None, None, taken])):
            self.assertEqual(self.post({'appointment_id': 1, 'new_slot_id': 20}).status_code, 409)