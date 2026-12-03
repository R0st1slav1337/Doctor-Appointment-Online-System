import { TranslatePipe } from '../../i18n/translate.pipe';
import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { environment } from '../../../environments/environment';
import { errorText } from '../../services/http-errors';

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
  // Week 14 - Rostislav: professional information (shown on the public profile page)
  experience_years: number | null;
  education: string | null;
  languages: string | null;
  biography: string | null;
}

// Week 14 - Rostislav: the professional information part of the add and edit forms
interface DoctorProfileForm {
  experience_years: number | null;
  education: string;
  languages: string;
  biography: string;
}

const EMPTY_PROFILE: DoctorProfileForm = { experience_years: null, education: '', languages: '', biography: '' };

// Week 14 - Rostislav: weekly schedule of a doctor (one row per weekday)
interface ScheduleDay {
  day_of_week: number;  // 1 = Monday ... 7 = Sunday
  name: string;
  is_working: boolean;
  start_time: string | null;  // 'HH:MM'
  end_time: string | null;
  lunch_start: string | null;
  lunch_end: string | null;
}

interface BookedOutside {
  appointment_id: number;
  patient_name: string;
  slot_date: string;
  start_time: string;
  end_time: string;
}

interface ScheduleResponse {
  doctor_id: number;
  full_name: string;
  days: ScheduleDay[];
  booked_outside: BookedOutside[];
  detail?: string;
}

// Week 14 - Rostislav: "Doctors" page of the admin panel: all doctors (edit, deactivate, activate)
// and the form to add a doctor. Appointments and leave requests moved to their own pages.
@Component({
  selector: 'app-admin-doctors',
  standalone: true,
  imports: [TranslatePipe, FormsModule, DatePipe],
  templateUrl: './admin-doctors.html',
  styleUrl: './admin-doctors.css'
})
export class AdminDoctors implements OnInit {
  private http = inject(HttpClient);

  specialties = signal<Specialty[]>([]);
  doctors = signal<AdminDoctor[]>([]);
  errorMessage = signal('');
  successMessage = signal('');
  loading = signal(false);
  deactivatingDoctorId = signal<number | null>(null);
  activatingDoctorId = signal<number | null>(null);

  fullName = '';
  email = '';
  specialtyId: number | null = null;
  room = '';
  fee: number | null = null;
  password = '';
  newProfile: DoctorProfileForm = { ...EMPTY_PROFILE };   // Week 14 - Rostislav

  // Week 13 - Rostislav: edit doctor profile
  editingDoctor = signal<AdminDoctor | null>(null);
  editSaving = signal(false);
  editError = signal('');
  editFullName = '';
  editSpecialtyId: number | null = null;
  editRoom = '';
  editFee: number | null = null;
  editProfile: DoctorProfileForm = { ...EMPTY_PROFILE };  // Week 14 - Rostislav
  // Week 14 - Rostislav: edit the weekly schedule, right under the doctor's row
  scheduleDoctorId = signal<number | null>(null);
  scheduleDays: ScheduleDay[] = [];
  bookedOutside = signal<BookedOutside[]>([]);
  scheduleLoading = signal(false);
  scheduleSaving = signal(false);
  scheduleError = signal('');

  ngOnInit(): void {
    this.http.get<Specialty[]>(`${API}/specialties/`).subscribe({
      next: (list) => this.specialties.set(list),
      error: (err) => this.errorMessage.set(errorText(err, 'Failed to load specialties.'))
    });

    this.loadDoctors();
  }

  loadDoctors() {
    this.http.get<AdminDoctor[]>(`${API}/admin/doctors/`).subscribe({
      next: (list) => this.doctors.set(list),
      error: (err) => this.errorMessage.set(errorText(err, 'Failed to load doctors.'))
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
      },
      error: (err) => {
        this.deactivatingDoctorId.set(null);
        this.errorMessage.set(errorText(err, 'Failed to deactivate doctor.'));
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
        this.errorMessage.set(errorText(err, 'Failed to activate doctor.'));
      }
    });
  }

  startEdit(doctor: AdminDoctor) {
    this.closeSchedule();
    this.editingDoctor.set(doctor);
    this.editError.set('');
    this.successMessage.set('');
    this.editFullName = doctor.full_name;
    this.editSpecialtyId = doctor.specialty_id;
    this.editRoom = doctor.room_number ?? '';
    this.editFee = doctor.consultation_fee_kzt;
    this.editProfile = {
      experience_years: doctor.experience_years,
      education: doctor.education ?? '',
      languages: doctor.languages ?? '',
      biography: doctor.biography ?? ''
    };
  }

  cancelEdit() {
    this.editingDoctor.set(null);
    this.editError.set('');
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
      consultation_fee_kzt: this.editFee,
      ...this.editProfile
    }).subscribe({
      next: () => {
        this.editSaving.set(false);
        this.editingDoctor.set(null);
        this.successMessage.set(`Profile of ${this.editFullName} updated.`);
        this.loadDoctors();
      },
      error: (err) => {
        this.editSaving.set(false);
        this.editError.set(errorText(err, 'Failed to update the doctor profile.'));
      }
    });
  }

  // Week 14 - Rostislav: open the doctor's weekly schedule
  openSchedule(doctor: AdminDoctor) {
    this.cancelEdit();
    this.successMessage.set('');
    this.scheduleError.set('');
    this.scheduleDays = [];
    this.bookedOutside.set([]);
    this.scheduleDoctorId.set(doctor.doctor_id);
    this.scheduleLoading.set(true);
    this.http.get<ScheduleResponse>(`${API}/admin/doctors/${doctor.doctor_id}/schedule/`).subscribe({
      next: (res) => this.showSchedule(res),
      error: (err) => {
        this.scheduleLoading.set(false);
        this.scheduleError.set(errorText(err, 'Failed to load the schedule.'));
      }
    });
  }

  closeSchedule() {
    this.scheduleDoctorId.set(null);
    this.scheduleError.set('');
  }

  // a day that becomes a working day gets the usual hours, so the admin does not type them every time
  toggleWorkingDay(day: ScheduleDay) {
    if (day.is_working && !day.start_time) {
      day.start_time = '09:00';
      day.end_time = '18:00';
      day.lunch_start = '13:00';
      day.lunch_end = '14:00';
    }
  }

  saveSchedule() {
    const doctorId = this.scheduleDoctorId();
    if (doctorId === null) return;
    this.scheduleError.set('');
    this.scheduleSaving.set(true);
    this.http.put<ScheduleResponse>(`${API}/admin/doctors/${doctorId}/schedule/`, { days: this.scheduleDays }).subscribe({
      next: (res) => {
        this.scheduleSaving.set(false);
        this.showSchedule(res);
        this.successMessage.set(`${res.full_name}: ${res.detail}`);
      },
      error: (err) => {
        this.scheduleSaving.set(false);
        this.scheduleError.set(errorText(err, 'Failed to save the schedule.'));
      }
    });
  }

  private showSchedule(res: ScheduleResponse) {
    // copies, so the form can change them freely
    this.scheduleDays = res.days.map((day) => ({ ...day }));
    this.bookedOutside.set(res.booked_outside);
    this.scheduleLoading.set(false);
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
        password: this.password,
        ...this.newProfile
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
          this.newProfile = { ...EMPTY_PROFILE };

          this.loadDoctors();
        },
        error: (err) => {
          this.loading.set(false);
          this.errorMessage.set(
            err.status === 403
              ? 'Only the administrator can add doctors.'
              : errorText(err, 'Could not add the doctor. Please try again.')
          );
        }
      });
  }
}
