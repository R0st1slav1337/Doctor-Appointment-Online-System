import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { environment } from '../../../environments/environment';

const API = environment.apiUrl;

interface Specialty {
  specialty_id: number;
  name: string;
}

interface AdminDoctor {
  doctor_id: number;
  full_name: string;
  email: string;
  specialty_id: number;
  specialty: string;
  room_number: string | null;
  consultation_fee_kzt: number;
  is_active: boolean;
}

interface AdminAppointment {
  appointment_id: number;
  doctor_id: number;
  specialty_id: number;
  patient_name: string;
  doctor_name: string;
  specialty: string;
  slot_date: string;
  start_time: string;
  end_time: string;
  reason: string | null;
}

// Week 13 - Rostislav: free times for the administrator's reschedule
interface FreeSlot {
  slot_id: number;
  doctor_id: number;
  doctor_name: string;
  specialty_id: number;
  specialty: string;
  slot_date: string;
  start_time: string;
  end_time: string;
}

interface DoctorSlots {
  doctor_id: number;
  doctor_name: string;
  slots: FreeSlot[];
}

interface PatientShort {
  patient_id: number;
  full_name: string;
  email: string;
  phone: string;
  birth_date: string;
}

// Week 12 - Gulsezim
// Doctor leave requests displayed on the administrator page.
interface DoctorLeaveRequest {
  request_id: number;
  doctor_id: number;
  doctor_name: string;
  start_date: string;
  end_date: string;
  reason: string;
  status: string;
  created_at: string;
}

@Component({
  selector: 'app-admin-doctors',
  standalone: true,
  imports: [FormsModule, DatePipe],
  templateUrl: './admin-doctors.html',
  styleUrl: './admin-doctors.css'
})
export class AdminDoctors implements OnInit {
  private http = inject(HttpClient);

  specialties = signal<Specialty[]>([]);
  doctors = signal<AdminDoctor[]>([]);
  appointments = signal<AdminAppointment[]>([]);
  errorMessage = signal('');
  successMessage = signal('');
  loading = signal(false);
  deactivatingDoctorId = signal<number | null>(null);
  activatingDoctorId = signal<number | null>(null);

  // Week 12 - Gulsezim
  // Leave requests and administrator decisions.
  leaveRequests = signal<DoctorLeaveRequest[]>([]);
  leaveLoading = signal(false);
  reviewingLeaveId = signal<number | null>(null);

  fullName = '';
  email = '';
  specialtyId: number | null = null;
  room = '';
  fee: number | null = null;
  password = '';
    // Week 13 - Rostislav: edit doctor profile
  editingDoctor = signal<AdminDoctor | null>(null);
  editSaving = signal(false);
  editError = signal('');
  editFullName = '';
  editSpecialtyId: number | null = null;
  editRoom = '';
  editFee: number | null = null;
  // Week 13 - Rostislav: reschedule any appointment (same doctor or same specialty)
  reschedulingId = signal<number | null>(null);
  rescheduleGroups = signal<DoctorSlots[]>([]);
  rescheduleLoading = signal(false);
  savingReschedule = signal(false);
  newSlotId: number | null = null;
  // Week 13 - Rostislav: book an appointment for a patient
  patientQuery = '';
  patientResults = signal<PatientShort[]>([]);
  searchingPatients = signal(false);
  selectedPatient = signal<PatientShort | null>(null);
  bookSlots = signal<FreeSlot[]>([]);
  bookDoctorId: number | null = null;
  bookSlotId: number | null = null;
  bookReason = '';
  booking = signal(false);
  bookError = signal('');
  bookSuccess = signal('');

  ngOnInit(): void {
    this.http.get<Specialty[]>(`${API}/specialties/`).subscribe({
      next: (list) => this.specialties.set(list),
      error: () => this.errorMessage.set('Failed to load specialties.')
    });

    this.loadDoctors();
    this.loadAppointments();

    // Week 12 - Gulsezim
    this.loadLeaveRequests();
  }

  loadDoctors() {
    this.http.get<AdminDoctor[]>(`${API}/admin/doctors/`).subscribe({
      next: (list) => this.doctors.set(list),
      error: () => this.errorMessage.set('Failed to load doctors.')
    });
  }

  loadAppointments() {
    this.http.get<AdminAppointment[]>(`${API}/admin/appointments/`).subscribe({
      next: (list) => this.appointments.set(list),
      error: () => this.errorMessage.set('Failed to load appointments.')
    });
  }

  deactivateDoctor(doctor: AdminDoctor) {
    if (!doctor.is_active || !window.confirm(`Deactivate ${doctor.full_name}? Future appointments may be reassigned.`)) return;
    this.errorMessage.set('');
    this.successMessage.set('');
    this.deactivatingDoctorId.set(doctor.doctor_id);
    this.http.post(`${API}/admin/doctors/${doctor.doctor_id}/deactivate/`, {}).subscribe({
      next: () => {
        this.deactivatingDoctorId.set(null);
        this.successMessage.set(`${doctor.full_name} deactivated.`);
        this.loadDoctors();
        this.loadAppointments();
      },
      error: (err) => {
        this.deactivatingDoctorId.set(null);
        this.errorMessage.set(err.error?.detail ?? 'Failed to deactivate doctor.');
      }
    });
  }

  activateDoctor(doctor: AdminDoctor) {
    if (doctor.is_active || !window.confirm(`Activate ${doctor.full_name} again? The doctor will be able to log in and get new appointments.`)) return;
    this.errorMessage.set('');
    this.successMessage.set('');
    this.activatingDoctorId.set(doctor.doctor_id);
    this.http.post(`${API}/admin/doctors/${doctor.doctor_id}/activate/`, {}).subscribe({
      next: () => {
        this.activatingDoctorId.set(null);
        this.successMessage.set(`${doctor.full_name} activated.`);
        this.loadDoctors();
      },
      error: (err) => {
        this.activatingDoctorId.set(null);
        this.errorMessage.set(err.error?.detail ?? 'Failed to activate doctor.');
      }
    });
  }

  startEdit(doctor: AdminDoctor) {
    this.editingDoctor.set(doctor);
    this.editError.set('');
    this.successMessage.set('');
    this.editFullName = doctor.full_name;
    this.editSpecialtyId = doctor.specialty_id;
    this.editRoom = doctor.room_number ?? '';
    this.editFee = doctor.consultation_fee_kzt;
  }

  cancelEdit() {
    this.editingDoctor.set(null);
    this.editError.set('');
  }
  
  // "sick_leave" -> "sick leave" (the CSS makes the first letter capital)
  humanize(value: string): string {
    return value.replace(/_/g, ' ');
  }

  saveEdit() {
    const doctor = this.editingDoctor();
    if (!doctor) return;
    this.editError.set('');
    this.editSaving.set(true);
    this.http.patch(`${API}/admin/doctors/${doctor.doctor_id}/`, {
      full_name: this.editFullName,
      specialty_id: this.editSpecialtyId,
      room_number: this.editRoom,
      consultation_fee_kzt: this.editFee
    }).subscribe({
      next: () => {
        this.editSaving.set(false);
        this.editingDoctor.set(null);
        this.successMessage.set(`Profile of ${this.editFullName} updated.`);
        this.loadDoctors();
        this.loadAppointments();
      },
      error: (err) => {
        this.editSaving.set(false);
        this.editError.set(err.error?.detail ?? 'Failed to update the doctor profile.');
      }
    });
  }

  cancelAppointment(appointmentId: number) {
    if (!window.confirm('Cancel this appointment?')) return;

    this.errorMessage.set('');
    this.successMessage.set('');

    this.http.post(`${API}/admin/appointments/`, {
      appointment_id: appointmentId
    }).subscribe({
      next: () => {
        this.successMessage.set('Appointment cancelled by administrator.');
        this.loadAppointments();
      },
      error: (err) => this.errorMessage.set(
        err.error?.detail ?? 'Failed to cancel appointment.'
      )
    });
  }

  startReschedule(a: AdminAppointment) {
    this.errorMessage.set('');
    this.successMessage.set('');
    this.newSlotId = null;
    this.rescheduleGroups.set([]);
    this.reschedulingId.set(a.appointment_id);
    this.rescheduleLoading.set(true);
    this.http.get<FreeSlot[]>(`${API}/free-slots/`).subscribe({
      next: (slots) => {
        // only doctors of the same specialty, grouped by doctor; the current doctor goes first
        const groups = new Map<number, DoctorSlots>();
        for (const s of slots.filter((slot) => slot.specialty_id === a.specialty_id)) {
          if (!groups.has(s.doctor_id)) {
            groups.set(s.doctor_id, { doctor_id: s.doctor_id, doctor_name: s.doctor_name, slots: [] });
          }
          groups.get(s.doctor_id)!.slots.push(s);
        }
        const list = [...groups.values()].sort(
          (x, y) => Number(y.doctor_id === a.doctor_id) - Number(x.doctor_id === a.doctor_id)
        );
        this.rescheduleGroups.set(list);
        this.rescheduleLoading.set(false);
      },
      error: () => {
        this.rescheduleLoading.set(false);
        this.errorMessage.set('Failed to load free times.');
      }
    });
  }

  closeReschedule() {
    this.reschedulingId.set(null);
    this.newSlotId = null;
  }

  confirmReschedule(appointmentId: number) {
    if (this.newSlotId === null) return;
    this.savingReschedule.set(true);
    this.http.post<{ detail: string }>(`${API}/admin/appointments/reschedule/`, {
      appointment_id: appointmentId,
      new_slot_id: this.newSlotId
    }).subscribe({
      next: (res) => {
        this.savingReschedule.set(false);
        this.closeReschedule();
        this.successMessage.set(res.detail);
        this.loadAppointments();
      },
      error: (err) => {
        this.savingReschedule.set(false);
        this.errorMessage.set(err.error?.detail ?? 'Failed to reschedule the appointment.');
      }
    });
  }

  searchPatients() {
    this.bookError.set('');
    this.bookSuccess.set('');
    this.searchingPatients.set(true);
    this.http.get<PatientShort[]>(`${API}/admin/patients/`, { params: { q: this.patientQuery.trim() } }).subscribe({
      next: (list) => {
        this.searchingPatients.set(false);
        this.patientResults.set(list);
        if (list.length === 0) this.bookError.set('No patients found.');
      },
      error: (err) => {
        this.searchingPatients.set(false);
        this.bookError.set(err.error?.detail ?? 'Failed to search patients.');
      }
    });
  }

  choosePatient(p: PatientShort) {
    this.selectedPatient.set(p);
    this.patientResults.set([]);
    this.bookDoctorId = null;
    this.bookSlotId = null;
    this.bookReason = '';
    this.bookError.set('');
    this.bookSuccess.set('');
    this.http.get<FreeSlot[]>(`${API}/free-slots/`).subscribe({
      next: (slots) => this.bookSlots.set(slots),
      error: () => this.bookError.set('Failed to load free times.')
    });
  }

  // one entry per doctor that has free times: "Therapist - Dr. Aigerim Nurtaeva"
  bookDoctors(): { doctor_id: number; label: string }[] {
    const seen = new Map<number, string>();
    for (const s of this.bookSlots()) {
      if (!seen.has(s.doctor_id)) seen.set(s.doctor_id, `${s.specialty} - ${s.doctor_name}`);
    }
    return [...seen.entries()]
      .map(([doctor_id, label]) => ({ doctor_id, label }))
      .sort((x, y) => x.label.localeCompare(y.label));
  }

  slotsOfBookDoctor(): FreeSlot[] {
    return this.bookSlots().filter((s) => s.doctor_id === this.bookDoctorId);
  }

  resetBooking() {
    this.selectedPatient.set(null);
    this.patientQuery = '';
    this.bookSlots.set([]);
    this.bookDoctorId = null;
    this.bookSlotId = null;
    this.bookReason = '';
    this.bookError.set('');
  }

  bookForPatient() {
    const patient = this.selectedPatient();
    if (!patient || this.bookSlotId === null) return;
    this.bookError.set('');
    this.booking.set(true);
    this.http.post<{ detail: string }>(`${API}/admin/appointments/book/`, {
      patient_id: patient.patient_id,
      slot_id: this.bookSlotId,
      reason: this.bookReason
    }).subscribe({
      next: (res) => {
        this.booking.set(false);
        this.resetBooking();
        this.bookSuccess.set(`${res.detail} (${patient.full_name})`);
        this.loadAppointments();
      },
      error: (err) => {
        this.booking.set(false);
        this.bookError.set(err.error?.detail ?? 'Failed to book the appointment.');
        // the slot may have just been taken: reload free times
        this.choosePatientSlotsOnly();
      }
    });
  }

  private choosePatientSlotsOnly() {
    this.bookSlotId = null;
    this.http.get<FreeSlot[]>(`${API}/free-slots/`).subscribe({
      next: (slots) => this.bookSlots.set(slots)
    });
  }

  submit() {
    this.errorMessage.set('');
    this.successMessage.set('');
    this.loading.set(true);

    this.http
      .post<{
        doctor_id: number;
        email: string;
        slots_created: number;
      }>(`${API}/admin/doctors/`, {
        full_name: this.fullName,
        email: this.email,
        specialty_id: this.specialtyId,
        room_number: this.room,
        consultation_fee_kzt: this.fee,
        password: this.password
      })
      .subscribe({
        next: (res) => {
          this.loading.set(false);

          this.successMessage.set(
            `Doctor added. Login: ${res.email}. Schedule: Mon-Fri 09:00-18:00, lunch 13:00-14:00, ${res.slots_created} slots for the next 14 days.`
          );

          this.fullName = '';
          this.email = '';
          this.specialtyId = null;
          this.room = '';
          this.fee = null;
          this.password = '';

          this.loadDoctors();
        },
        error: (err) => {
          this.loading.set(false);
          this.errorMessage.set(
            err.status === 403
              ? 'Only the administrator can add doctors.'
              : err.error?.detail ?? 'Failed to connect to the server.'
          );
        }
      });
  }

  // Week 12 - Gulsezim
  // Load all vacation, sick leave and day-off requests.
  loadLeaveRequests() {
    this.leaveLoading.set(true);

    this.http.get<DoctorLeaveRequest[]>(
      `${API}/admin/leave/`
    ).subscribe({
      next: (list) => {
        this.leaveRequests.set(list);
        this.leaveLoading.set(false);
      },
      error: (err) => {
        this.leaveLoading.set(false);
        this.errorMessage.set(
          err.error?.detail ?? 'Failed to load leave requests.'
        );
      }
    });
  }

  // Week 12 - Gulsezim
  // Approve or reject the doctor's absence request.
  // Only the backend can make the final decision.
  reviewLeave(
    requestId: number,
    decision: 'approved' | 'rejected'
  ) {
    const action = decision === 'approved' ? 'approve' : 'reject';

    if (!window.confirm(`Do you want to ${action} this leave request?`)) {
      return;
    }

    this.errorMessage.set('');
    this.successMessage.set('');
    this.reviewingLeaveId.set(requestId);

    this.http.post(`${API}/admin/leave/review/`, {
      request_id: requestId,
      decision
    }).subscribe({
      next: () => {
        this.reviewingLeaveId.set(null);

        this.successMessage.set(
          `Leave request ${decision} successfully.`
        );

        this.loadLeaveRequests();
      },
      error: (err) => {
        this.reviewingLeaveId.set(null);

        this.errorMessage.set(
          err.error?.detail ?? 'Failed to review leave request.'
        );
      }
    });
  }
}
