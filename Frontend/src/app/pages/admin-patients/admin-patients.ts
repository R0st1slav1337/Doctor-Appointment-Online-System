import { TranslatePipe } from '../../i18n/translate.pipe';
import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { environment } from '../../../environments/environment';
import { PhoneCountry, PhoneService } from '../../services/PhoneService';
import { errorText } from '../../services/http-errors';

const API = environment.apiUrl;

interface AdminPatient {
  patient_id: number;
  full_name: string;
  email: string;
  phone: string;          // E.164: +77011234567
  phone_country: string;  // KZ
  phone_local: string;    // 7011234567 (without the country code)
  birth_date: string;
  active_appointments: number;
}

interface ResetResult {
  patient_id: number;
  full_name: string;
  email: string;
  temporary_password: string;
}

// Week 14 - Rostislav: "Patients" page of the admin panel.
// The administrator finds a patient (name, email or phone) and edits his data.
// The server checks everything again: unique phone and email, phone length for the country.
@Component({
  selector: 'app-admin-patients',
  standalone: true,
  imports: [TranslatePipe, FormsModule, DatePipe],
  templateUrl: './admin-patients.html',
  styleUrl: './admin-patients.css'
})
export class AdminPatients implements OnInit {
  private http = inject(HttpClient);
  phones = inject(PhoneService);

  patients = signal<AdminPatient[]>([]);
  countries = signal<PhoneCountry[]>([]);
  loading = signal(false);
  errorMessage = signal('');
  successMessage = signal('');
  query = '';
  shownQuery = signal('');

  // edit form, shown right under the patient's row
  editingId = signal<number | null>(null);
  saving = signal(false);
  editError = signal('');
  editFullName = '';
  editEmail = '';
  editCountry = 'KZ';
  editPhone = '';
  editBirthDate = '';

  // Week 14 - Amina: password reset. The temporary password lives only in this signal (the page memory):
  // it is shown once, never saved in the browser, and disappears when the box is closed or the page is left.
  resettingId = signal<number | null>(null);
  resetResult = signal<ResetResult | null>(null);
  copied = signal(false);

  ngOnInit(): void {
    this.phones.countries$.subscribe({
      next: (list) => this.countries.set(list)
    });
    this.load();
  }

  load(): void {
    const q = this.query.trim();
    if (q.length === 1) {
      this.errorMessage.set('Enter at least 2 characters of the name, email or phone.');
      return;
    }
    this.loading.set(true);
    this.errorMessage.set('');
    const params: Record<string, string> = q ? { q } : {};
    this.http.get<AdminPatient[]>(`${API}/admin/patients/`, { params }).subscribe({
      next: (list) => {
        this.patients.set(list);
        this.shownQuery.set(q);
        this.loading.set(false);
      },
      error: (err) => {
        this.loading.set(false);
        this.errorMessage.set(errorText(err, 'Failed to load patients.'));
      }
    });
  }

  showAll(): void {
    this.query = '';
    this.load();
  }

  country(code: string): PhoneCountry | undefined {
    return this.countries().find((c) => c.country_code === code);
  }

  phoneText(p: AdminPatient): string {
    return this.phones.formatStored(this.country(p.phone_country), p.phone);
  }

  startEdit(p: AdminPatient): void {
    this.editingId.set(p.patient_id);
    this.editError.set('');
    this.successMessage.set('');
    this.editFullName = p.full_name;
    this.editEmail = p.email;
    this.editCountry = p.phone_country;
    this.editPhone = p.phone_local;
    this.editBirthDate = p.birth_date;
  }

  cancelEdit(): void {
    this.editingId.set(null);
    this.editError.set('');
  }

  save(p: AdminPatient): void {
    if (!this.phones.isValidLength(this.country(this.editCountry), this.editPhone)) {
      this.editError.set('Check the length of the phone number for the chosen country.');
      return;
    }
    this.saving.set(true);
    this.editError.set('');
    this.http.patch<AdminPatient & { detail: string }>(`${API}/admin/patients/${p.patient_id}/`, {
      full_name: this.editFullName,
      email: this.editEmail,
      phone_country: this.editCountry,
      phone: this.phones.digits(this.editPhone),
      birth_date: this.editBirthDate
    }).subscribe({
      next: (saved) => {
        this.saving.set(false);
        this.editingId.set(null);
        // show the new data in the table without loading the whole list again
        this.patients.update((list) => list.map((row) => (row.patient_id === saved.patient_id ? saved : row)));
        this.successMessage.set(
          saved.email !== p.email
            ? `${saved.detail} The patient now logs in with ${saved.email}.`
            : `${saved.detail} (${saved.full_name})`
        );
      },
      error: (err) => {
        this.saving.set(false);
        this.editError.set(errorText(err, 'Failed to save the patient data.'));
      }
    });
  }

  // Week 14 - Amina: the patient forgot the password and called the clinic.
  resetPassword(p: AdminPatient): void {
    if (!window.confirm(`Reset the password of ${p.full_name}?\n\nThe patient will be logged out on all devices `
      + 'and will need the temporary password to log in.')) {
      return;
    }
    this.errorMessage.set('');
    this.successMessage.set('');
    this.resetResult.set(null);
    this.copied.set(false);
    this.resettingId.set(p.patient_id);
    this.http.post<{ email: string; temporary_password: string }>(
      `${API}/admin/patients/${p.patient_id}/reset-password/`, {}
    ).subscribe({
      next: (res) => {
        this.resettingId.set(null);
        this.resetResult.set({ patient_id: p.patient_id, full_name: p.full_name, email: res.email,
                               temporary_password: res.temporary_password });
        window.scrollTo({ top: 0, behavior: 'smooth' });   // the box is above the table
      },
      error: (err) => {
        this.resettingId.set(null);
        this.errorMessage.set(errorText(err, 'Could not reset the password. Please try again.'));
      }
    });
  }

  copyPassword(): void {
    const result = this.resetResult();
    if (!result) {
      return;
    }
    navigator.clipboard?.writeText(result.temporary_password).then(
      () => this.copied.set(true),
      () => this.copied.set(false)
    );
  }

  closeReset(): void {
    this.resetResult.set(null);
    this.copied.set(false);
  }
}
