import { TranslationService } from '../../i18n/translation.service';
import { TranslatePipe } from '../../i18n/translate.pipe';
import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { environment } from '../../../environments/environment';
import { errorText } from '../../services/http-errors';

const API = environment.apiUrl;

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

// Week 13 - Rostislav: free times for the administrator's reschedule and booking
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

// Week 14 - Rostislav: "Appointments" page of the admin panel
// (moved from the old single admin page): book for a patient, reschedule or cancel active appointments.
@Component({
  selector: 'app-admin-appointments',
  standalone: true,
  imports: [TranslatePipe, FormsModule, DatePipe],
  templateUrl: './admin-appointments.html',
  styleUrl: './admin-appointments.css'
})
export class AdminAppointments implements OnInit {
  private readonly translation = inject(TranslationService);
  private http = inject(HttpClient);

  appointments = signal<AdminAppointment[]>([]);
  errorMessage = signal('');
  successMessage = signal('');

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
    this.loadAppointments();
  }

  loadAppointments() {
    this.http.get<AdminAppointment[]>(`${API}/admin/appointments/`).subscribe({
      next: (list) => this.appointments.set(list),
      error: (err) => this.errorMessage.set(errorText(err, 'Failed to load appointments.'))
    });
  }

  cancelAppointment(appointmentId: number) {
    if (!window.confirm(this.translation.translate('Cancel this appointment?'))) return;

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
        errorText(err, 'Failed to cancel appointment.')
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
      error: (err) => {
        this.rescheduleLoading.set(false);
        this.errorMessage.set(errorText(err, 'Failed to load free times.'));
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
        this.errorMessage.set(errorText(err, 'Failed to reschedule the appointment.'));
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
        this.bookError.set(errorText(err, 'Failed to search patients.'));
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
      error: (err) => this.bookError.set(errorText(err, 'Failed to load free times.'))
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
        this.bookError.set(errorText(err, 'Failed to book the appointment.'));
        // the slot may have just been taken: reload free times
        this.reloadBookSlots();
      }
    });
  }

  private reloadBookSlots() {
    this.bookSlotId = null;
    this.http.get<FreeSlot[]>(`${API}/free-slots/`).subscribe({
      next: (slots) => this.bookSlots.set(slots)
    });
  }
}
