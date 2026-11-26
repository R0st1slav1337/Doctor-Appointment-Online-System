from unittest.mock import MagicMock, patch
from django.contrib.auth.models import Group, User
from django.test import TestCase
from rest_framework.test import APIClient


class NotificationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.patient = User.objects.create_user(username='patient@notification.test')
        self.patient.groups.add(Group.objects.get_or_create(name='patient')[0])
        self.admin = User.objects.create_user(username='admin@notification.test')
        self.admin.groups.add(Group.objects.get_or_create(name='admin')[0])

    def test_anonymous_denied(self):
        self.assertEqual(self.client.get('/api/me/notifications/').status_code, 401)

    def test_admin_denied(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get('/api/me/notifications/').status_code, 403)

    @patch('api.notifications.connection')
    def test_read_ownership(self, connection):
        self.client.force_authenticate(self.patient)
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = None
        self.assertEqual(self.client.post('/api/me/notifications/99/read/').status_code, 404)
        self.assertEqual(cursor.execute.call_args.args[1], [self.patient.username, 99])
        cursor.fetchone.return_value = (99,)
        self.assertEqual(self.client.post('/api/me/notifications/99/read/').status_code, 200)

    @patch('api.notifications.Patients')
    @patch('api.notifications.connection')
    def test_list_scoped_to_patient(self, connection, patients):
        self.client.force_authenticate(self.patient)
        patients.objects.filter.return_value.first.return_value = MagicMock(patient_id=7)
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.description = [('notification_id',)]
        cursor.fetchall.return_value = [(4,)]
        response = self.client.get('/api/me/notifications/')
        self.assertEqual(response.data, [{'notification_id': 4}])
        self.assertEqual(cursor.execute.call_args.args[1], [7])

    @patch('api.notifications.connection')
    def test_alternative_wrong_specialty(self, connection):
        self.client.force_authenticate(self.patient)
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.side_effect = [(7, 'reason', 2, 10), (3,)]
        response = self.client.post('/api/me/appointments/alternative/',
                                    {'appointment_id': 1, 'new_slot_id': 20}, format='json')
        self.assertEqual(response.status_code, 400)

    @patch('api.notifications.connection')
    def test_alternative_success(self, connection):
        self.client.force_authenticate(self.patient)
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.side_effect = [(7, 'reason', 2, 10), (2,), (44,)]
        response = self.client.post('/api/me/appointments/alternative/',
                                    {'appointment_id': 1, 'new_slot_id': 20}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['appointment_id'], 44)
