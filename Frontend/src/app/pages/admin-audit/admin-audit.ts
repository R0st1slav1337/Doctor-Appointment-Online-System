import { TranslatePipe } from '../../i18n/translate.pipe';
import { Component, inject, OnInit, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { environment } from '../../../environments/environment';
import { errorText } from '../../services/http-errors';

const API = environment.apiUrl;

interface HistoryRow {
  audit_id: number;
  appointment_id: number;
  action: 'created' | 'status_changed' | 'slot_changed' | 'rebooking_changed' | 'reason_changed';
  old_status: string | null;
  new_status: string | null;
  old_rebooking: string | null;
  new_rebooking: string | null;
  changed_by: string;  // email of the site user, or the database user for direct changes
  db_user: string;     // database role the change came through (clinic_app = the site)
  changed_at: string;
  patient_name: string;
  patient_email: string;
  patient_phone: string;
  doctor_name: string;
  specialty: string;
  slot_date: string;
  start_time: string;
  old_slot_date: string | null;
  old_start_time: string | null;
}

// Week 14 - Rostislav: lists for the search filters
interface DoctorOption {
  doctor_id: number;
  full_name: string;
  specialty_id: number;
}

interface SpecialtyOption {
  specialty_id: number;
  name: string;
}

// Week 14 - Rostislav: search filters; an empty value is not sent to the server
interface HistoryFilters {
  q: string;
  specialty_id: number | null;
  doctor_id: number | null;
  action: string;
  date_from: string;
  date_to: string;
}

const EMPTY_FILTERS: HistoryFilters = {
  q: '', specialty_id: null, doctor_id: null, action: '', date_from: '', date_to: ''
};

// Week 13 - Amina: change history of appointments (audit log), admin only.
// The rows are written by the database trigger trg_appointments_audit; the site can only read them,
// so nobody can hide a change from this page.
// Week 14 - Rostislav: search by patient, doctor, specialty, type of change and visit date
// (before, only by the appointment number).
@Component({
  selector: 'app-admin-audit',
  standalone: true,
  imports: [TranslatePipe, FormsModule, DatePipe],
  templateUrl: './admin-audit.html',
  styleUrl: './admin-audit.css'
})
export class AdminAudit implements OnInit {
  private http = inject(HttpClient);

  rows = signal<HistoryRow[]>([]);
  loading = signal(true);
  errorMessage = signal('');

  filters: HistoryFilters = { ...EMPTY_FILTERS };
  shownAppointment = signal<number | null>(null);  // "#15" was clicked: the full history of one appointment
  searchActive = signal(false);                    // the shown rows are filtered

  doctors = signal<DoctorOption[]>([]);
  specialties = signal<SpecialtyOption[]>([]);
  actions = [
    { value: 'created', label: 'Booked' },
    { value: 'status_changed', label: 'Status changed' },
    { value: 'slot_changed', label: 'Time changed' },
    { value: 'rebooking_changed', label: 'Rebooking' },
    { value: 'reason_changed', label: 'Reason edited' }
  ];

  ngOnInit(): void {
    this.http.get<DoctorOption[]>(`${API}/admin/doctors/`).subscribe({
      next: (list) => this.doctors.set([...list].sort((x, y) => x.full_name.localeCompare(y.full_name)))
    });
    this.http.get<SpecialtyOption[]>(`${API}/specialties/`).subscribe({
      next: (list) => this.specialties.set(list)
    });
    this.load();
  }

  // only the doctors of the chosen specialty (all doctors when no specialty is chosen)
  doctorOptions(): DoctorOption[] {
    const specialtyId = this.filters.specialty_id;
    return specialtyId === null ? this.doctors() : this.doctors().filter((d) => d.specialty_id === specialtyId);
  }

  search(): void {
    this.shownAppointment.set(null);
    this.load();
  }

  showOne(appointmentId: number): void {
    this.shownAppointment.set(appointmentId);
    this.load();
  }

  reset(): void {
    this.filters = { ...EMPTY_FILTERS };
    this.shownAppointment.set(null);
    this.load();
  }

  load(): void {
    const params = this.buildParams();
    if (params === null) {
      return;
    }
    this.loading.set(true);
    this.errorMessage.set('');
    this.http.get<HistoryRow[]>(`${API}/admin/audit/`, { params }).subscribe({
      next: (rows) => {
        this.rows.set(rows);
        this.searchActive.set(Object.keys(params).length > 0);
        this.loading.set(false);
      },
      error: (err) => {
        this.errorMessage.set(errorText(err, 'Could not load the change history. Please try again.'));
        this.loading.set(false);
      }
    });
  }

  // query parameters for the server; null = the filters are not valid
  private buildParams(): Record<string, string> | null {
    const appointmentId = this.shownAppointment();
    if (appointmentId !== null) {
      return { appointment_id: String(appointmentId) };
    }
    const f = this.filters;
    if (f.date_from && f.date_to && f.date_from > f.date_to) {
      this.errorMessage.set('"Visit date from" must not be later than "visit date to".');
      return null;
    }
    const params: Record<string, string> = {};
    if (f.q.trim()) params['q'] = f.q.trim();
    if (f.specialty_id !== null) params['specialty_id'] = String(f.specialty_id);
    if (f.doctor_id !== null) params['doctor_id'] = String(f.doctor_id);
    if (f.action) params['action'] = f.action;
    if (f.date_from) params['date_from'] = f.date_from;
    if (f.date_to) params['date_to'] = f.date_to;
    return params;
  }

  cardTitle(): string {
    const appointmentId = this.shownAppointment();
    if (appointmentId !== null) return `Appointment #${appointmentId}`;
    return this.searchActive() ? 'Search results' : 'Latest changes';
  }

  actionLabel(row: HistoryRow): string {
    switch (row.action) {
      case 'created':
        return 'Booked';
      case 'status_changed':
        return `${row.old_status} → ${row.new_status}`;
      case 'slot_changed':
        return 'Time changed';
      case 'rebooking_changed':
        return `Rebooking: ${row.old_rebooking ?? '—'} → ${row.new_rebooking ?? '—'}`;
      default:
        return 'Reason edited';
    }
  }

  badgeClass(row: HistoryRow): string {
    if (row.action === 'created') {
      return 'ui-badge-blue';
    }
    if (row.new_status === 'cancelled' || row.new_status === 'no_show') {
      return 'ui-badge-red';
    }
    if (row.new_status === 'completed') {
      return 'ui-badge-green';
    }
    return 'ui-badge-orange';
  }

  // a change made directly in the database (not through the site) is marked on the page
  isDirect(row: HistoryRow): boolean {
    return row.db_user !== 'clinic_app' && !row.changed_by.includes('@');
  }
}