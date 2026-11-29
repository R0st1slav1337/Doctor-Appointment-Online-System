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

// Week 14 - Rostislav: "Doctors" page of the admin panel: all doctors (edit, deactivate, activate)
// and the form to add a doctor. Appointments and leave requests moved to their own pages.
@Component({
  selector: 'app-admin-doctors',
  standalone: true,
  imports: [FormsModule],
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

  // Week 13 - Rostislav: edit doctor profile
  editingDoctor = signal<AdminDoctor | null>(null);
  editSaving = signal(false);
  editError = signal('');
  editFullName = '';
  editSpecialtyId: number | null = null;
  editRoom = '';
  editFee: number | null = null;

  ngOnInit(): void {
    this.http.get<Specialty[]>(`${API}/specialties/`).subscribe({
      next: (list) => this.specialties.set(list),
      error: () => this.errorMessage.set('Failed to load specialties.')
    });

    this.loadDoctors();
  }

  loadDoctors() {
    this.http.get<AdminDoctor[]>(`${API}/admin/doctors/`).subscribe({
      next: (list) => this.doctors.set(list),
      error: () => this.errorMessage.set('Failed to load doctors.')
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
      },
      error: (err) => {
        this.editSaving.set(false);
        this.editError.set(err.error?.detail ?? 'Failed to update the doctor profile.');
      }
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
}
