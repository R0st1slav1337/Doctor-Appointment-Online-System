
from django.urls import path
from .views import (
    activate_doctor, admin_book_appointment, admin_patients, admin_reschedule_appointment, doctors_list, edit_doctor, free_slots_list, login, me, register,
    phone_countries_list, specialties_list, admin_doctors, doctor_load_report, report_doctors,
    logout, change_password, my_profile, my_appointments,
    book_appointment, admin_appointments, cancel_my_appointment,
    deactivate_doctor, reschedule_my_appointment, respond_to_rebooking, edit_my_appointment_reason,

    download_doctor_load_report, submit_doctor_review, doctor_schedule,
  
    admin_audit_log, admin_patient_detail, admin_reset_patient_password,
)

# Week 12 - Gulsezim
# Doctor Dashboard: patients, appointment results and leave requests.
from .doctor_dashboard import (
    doctor_today,
    doctor_mark_appointment,
    doctor_leave,
    admin_leave_requests,
    admin_review_leave,
    doctor_day,
)

from .notifications import my_notifications, read_notification, choose_alternative

urlpatterns = [
    path('me/notifications/', my_notifications),
    path('me/notifications/<int:notification_id>/read/', read_notification),
    path('me/appointments/alternative/', choose_alternative),
    path('doctors/', doctors_list),
    path('free-slots/', free_slots_list),
    path('appointments/', book_appointment),
    path('admin/appointments/', admin_appointments),
    path('admin/audit/', admin_audit_log),   # Week 13 - Amina: change history
    path('login/', login),
    path('register/', register),
    path('phone-countries/', phone_countries_list),
    path('me/', me),
    path('me/profile/', my_profile),
    path('me/appointments/', my_appointments),
    path('admin/appointments/reschedule/', admin_reschedule_appointment),
    path('admin/appointments/book/', admin_book_appointment),
    path('admin/patients/', admin_patients),
    path('admin/patients/<int:patient_id>/', admin_patient_detail),   # Week 14 - Rostislav
    path('admin/patients/<int:patient_id>/reset-password/', admin_reset_patient_password),   # Week 14 - Amina
    path('me/appointments/cancel/', cancel_my_appointment),
    path('me/appointments/reason/', edit_my_appointment_reason),   # Week 14 - Rostislav
    path('me/password/', change_password),
    path('logout/', logout),
    path('specialties/', specialties_list),
    path('admin/doctors/', admin_doctors),
    path('admin/doctors/<int:doctor_id>/', edit_doctor),
    path('admin/doctors/<int:doctor_id>/deactivate/', deactivate_doctor),
    path('admin/doctors/<int:doctor_id>/activate/', activate_doctor),
    path('admin/doctors/<int:doctor_id>/schedule/', doctor_schedule),   # Week 14 - Rostislav
    path('me/appointments/reschedule/', reschedule_my_appointment),
    path('me/appointments/rebooking/', respond_to_rebooking),
    path('reports/doctor-load/', doctor_load_report),
    path('reports/doctors/', report_doctors),
    path('reports/doctor-load/download/', download_doctor_load_report),
    path('me/reviews/', submit_doctor_review),

    # Week 12 - Gulsezim
    # Doctor can see today's patients and update visit results.
    path('doctor/today/', doctor_today),
    path('doctor/day/', doctor_day),                                # Week 14 - Rostislav
    path('doctor/appointments/mark/', doctor_mark_appointment),

    # Doctor sends vacation or sick leave requests.
    path('doctor/leave/', doctor_leave),

    # Administrator approves or rejects doctor leave requests.
    path('admin/leave/', admin_leave_requests),
    path('admin/leave/review/', admin_review_leave),
]
