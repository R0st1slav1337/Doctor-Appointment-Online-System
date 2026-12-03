"""Week 11: five isolated API tests. No clinic PostgreSQL tables required.

Integration of the PostgreSQL rebooking trigger must be tested separately against
a real clinic database loaded from database/ SQL scripts.
"""
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import Group, User
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient


URL = '/api/admin/doctors/7/deactivate/'


class DoctorDeactivationAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for role in ('admin', 'patient', 'doctor', 'manager'):
            user = User.objects.create_user(username=f'{role}@test.local', password='Str0ng-Pass-77')
            user.groups.add(Group.objects.get_or_create(name=role)[0])
            Token.objects.create(user=user)

    def client_for(self, role=None):
        client = APIClient()
        if role:
            user = User.objects.get(username=f'{role}@test.local')
            client.credentials(HTTP_AUTHORIZATION='Token ' + user.auth_token.key)
        return client

    def test_1_visitor_is_denied_401(self):
        self.assertEqual(self.client_for().post(URL).status_code, 401)

    def test_2_non_admin_roles_are_denied_403(self):
        for role in ('patient', 'doctor', 'manager'):
            with self.subTest(role=role):
                self.assertEqual(self.client_for(role).post(URL).status_code, 403)

    @patch('api.views.Doctors.objects.select_for_update')
    def test_3_missing_doctor_returns_404(self, select_for_update):
        select_for_update.return_value.filter.return_value.first.return_value = None
        response = self.client_for('admin').post(URL)
        self.assertEqual(response.status_code, 404)

    @patch('api.views.Doctors.objects.select_for_update')
    def test_4_already_inactive_returns_409(self, select_for_update):
        doctor = MagicMock(is_active=False)
        select_for_update.return_value.filter.return_value.first.return_value = doctor
        response = self.client_for('admin').post(URL)
        self.assertEqual(response.status_code, 409)
        doctor.save.assert_not_called()

    @patch('api.views.Doctors.objects.select_for_update')
    def test_5_admin_deactivates_doctor(self, select_for_update):
        doctor = MagicMock(is_active=True)
        select_for_update.return_value.filter.return_value.first.return_value = doctor
        response = self.client_for('admin').post(URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['is_active'], False)
        self.assertFalse(doctor.is_active)
        doctor.save.assert_called_once_with(update_fields=['is_active'])

ACTIVATE_URL = '/api/admin/doctors/7/activate/'


class DoctorActivationAPITests(DoctorDeactivationAPITests.__base__):
    setUpTestData = DoctorDeactivationAPITests.setUpTestData
    client_for = DoctorDeactivationAPITests.client_for

    @patch('api.views.Doctors.objects.select_for_update')
    def test_already_active_returns_409(self, select_for_update):
        select_for_update.return_value.filter.return_value.first.return_value = MagicMock(is_active=True)
        self.assertEqual(self.client_for('admin').post(ACTIVATE_URL).status_code, 409)

    @patch('api.views._generate_slots_ahead')
    @patch('api.views.Doctors.objects.select_for_update')
    def test_admin_activates_doctor_and_login_works_again(self, select_for_update, generate):
        user = User.objects.create_user(username='doc7@test.local', password='Str0ng-Pass-77', is_active=False)
        doctor = MagicMock(is_active=False, email='doc7@test.local')
        select_for_update.return_value.filter.return_value.first.return_value = doctor
        response = self.client_for('admin').post(ACTIVATE_URL)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(doctor.is_active)
        generate.assert_called_once()
        user.refresh_from_db()
        self.assertTrue(user.is_active)

    def test_deactivated_account_cannot_log_in(self):
        User.objects.create_user(username='off@test.local', password='Str0ng-Pass-77', is_active=False)
        response = APIClient().post('/api/login/', {'email': 'off@test.local', 'password': 'Str0ng-Pass-77'})
        self.assertEqual(response.status_code, 403)

EDIT_URL = '/api/admin/doctors/7/'
VALID_EDIT = {'full_name': 'Dr. New Name', 'specialty_id': 1, 'room_number': '204', 'consultation_fee_kzt': 9000}


class DoctorEditAPITests(DoctorDeactivationAPITests.__base__):
    setUpTestData = DoctorDeactivationAPITests.setUpTestData
    client_for = DoctorDeactivationAPITests.client_for

    def test_bad_fee_returns_400(self):
        response = self.client_for('admin').patch(
            EDIT_URL, {**VALID_EDIT, 'consultation_fee_kzt': 999999}, format='json')
        self.assertEqual(response.status_code, 400)

    @patch('api.views.Specialties.objects.filter')
    @patch('api.views.Doctors.objects.select_for_update')
    def test_missing_doctor_returns_404(self, select_for_update, specialties):
        specialties.return_value.first.return_value = MagicMock()
        select_for_update.return_value.filter.return_value.first.return_value = None
        response = self.client_for('admin').patch(EDIT_URL, VALID_EDIT, format='json')
        self.assertEqual(response.status_code, 404)

    @patch('api.views.Specialties.objects.filter')
    @patch('api.views.Doctors.objects.select_for_update')
    def test_admin_edits_doctor(self, select_for_update, specialties):
        specialty = MagicMock(specialty_id=1)
        specialty.name = 'Therapist'
        specialties.return_value.first.return_value = specialty
        # Week 14 - Rostislav: the answer also has the profile fields; a MagicMock attribute is not JSON
        doctor = MagicMock(doctor_id=7, email='doc7@test.local', is_active=True,
                           experience_years=None, education=None, languages=None, biography=None)
        select_for_update.return_value.filter.return_value.first.return_value = doctor

        response = self.client_for('admin').patch(EDIT_URL, VALID_EDIT, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(doctor.full_name, 'Dr. New Name')
        self.assertEqual(doctor.consultation_fee_kzt, 9000)
        self.assertEqual(response.data['specialty'], 'Therapist')
        doctor.save.assert_called_once()