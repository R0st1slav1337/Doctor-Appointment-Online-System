import { TranslatePipe } from '../../i18n/translate.pipe';
import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { environment } from '../../../environments/environment';
import { errorText } from '../../services/http-errors';

const API = environment.apiUrl;

interface LoadRow {
  doctor_id: number;
  doctor_name: string;
  total_slots: number;
  booked_appointments: number;
  pending_appointments: number;
  completed_appointments: number;
  cancelled_appointments: number;
  no_show_appointments: number;
}

interface DoctorOption {
  doctor_id: number;
  full_name: string;
}

type StatusKey = 'booked_appointments' | 'pending_appointments' | 'completed_appointments'
  | 'cancelled_appointments' | 'no_show_appointments';

interface ChartStatus {
  key: StatusKey;
  label: string;
}

@Component({
  selector: 'app-reports',
  standalone: true,
  imports: [FormsModule, TranslatePipe],
  templateUrl: './reports.html',
  styleUrl: './reports.css'
})
export class Reports implements OnInit {
  private http = inject(HttpClient);

  rows = signal<LoadRow[]>([]);
  doctors = signal<DoctorOption[]>([]);
  errorMessage = signal('');
  loading = signal(true);
  downloading = signal(false);
  dateFrom = signal('');
  dateTo = signal('');
  doctorFilter = signal('');

  readonly chartStatuses: ChartStatus[] = [
    { key: 'booked_appointments', label: 'Booked' },
    { key: 'pending_appointments', label: 'Pending' },
    { key: 'completed_appointments', label: 'Completed' },
    { key: 'cancelled_appointments', label: 'Cancelled' },
    { key: 'no_show_appointments', label: 'No-show' },
  ];

  totalSlots = computed(() => this.rows().reduce((sum, row) => sum + row.total_slots, 0));
  totalAppointments = computed(() => this.rows().reduce((sum, row) => sum + this.appointmentCount(row), 0));
  totalCancelled = computed(() => this.rows().reduce((sum, row) => sum + row.cancelled_appointments, 0));
  averageLoad = computed(() => {
    const slots = this.totalSlots();
    const visits = this.rows().reduce((sum, row) => sum + this.occupiedCount(row), 0);
    return slots ? Math.min(100, Math.round((visits / slots) * 100)) : 0;
  });
  busiestDoctor = computed(() => [...this.rows()].sort((a, b) => this.percent(b) - this.percent(a))[0] ?? null);
  maxDoctorAppointments = computed(() => Math.max(0, ...this.rows().map((row) => this.appointmentCount(row))));
  selectedDoctorName = computed(() => this.doctors().find(
    (doctor) => doctor.doctor_id.toString() === this.doctorFilter()
  )?.full_name ?? '');

  ngOnInit(): void {
    const start = new Date();
    const end = new Date(start);
    end.setDate(end.getDate() + 14);
    this.dateFrom.set(this.localDate(start));
    this.dateTo.set(this.localDate(end));

    this.http.get<DoctorOption[]>(`${API}/reports/doctors/`).subscribe({
      next: (doctors) => this.doctors.set(doctors),
      error: (err) => this.errorMessage.set(errorText(err, 'Could not load the doctor list. Please try again.'))
    });
    this.loadReport();
  }

  private localDate(value: Date): string {
    const year = value.getFullYear();
    const month = String(value.getMonth() + 1).padStart(2, '0');
    const day = String(value.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
  }

  private queryString(): string {
    const params = new URLSearchParams({ date_from: this.dateFrom(), date_to: this.dateTo() });
    if (this.doctorFilter()) params.set('doctor_id', this.doctorFilter());
    return params.toString();
  }

  applyFilters(): void {
    if (!this.validateFilters()) return;
    this.loadReport();
  }

  private validateFilters(): boolean {
    if (!this.dateFrom() || !this.dateTo()) {
      this.errorMessage.set('Choose both a start date and an end date.');
      return false;
    }
    if (this.dateFrom() > this.dateTo()) {
      this.errorMessage.set('The start date must be on or before the end date.');
      return false;
    }
    return true;
  }

  resetFilters(): void {
    const start = new Date();
    const end = new Date(start);
    end.setDate(end.getDate() + 14);
    this.dateFrom.set(this.localDate(start));
    this.dateTo.set(this.localDate(end));
    this.doctorFilter.set('');
    this.loadReport();
  }

  private loadReport(): void {
    this.loading.set(true);
    this.errorMessage.set('');
    this.http.get<LoadRow[]>(`${API}/reports/doctor-load/?${this.queryString()}`).subscribe({
      next: (rows) => { this.rows.set(rows); this.loading.set(false); },
      error: (err) => {
        this.errorMessage.set(errorText(err, 'Could not load the report. Please try again.'));
        this.loading.set(false);
      }
    });
  }

  percent(row: LoadRow): number {
    return row.total_slots ? Math.min(100, Math.round((100 * this.occupiedCount(row)) / row.total_slots)) : 0;
  }

  occupiedCount(row: LoadRow): number {
    return row.booked_appointments + row.pending_appointments
      + row.completed_appointments + row.no_show_appointments;
  }

  appointmentCount(row: LoadRow): number {
    return this.occupiedCount(row) + row.cancelled_appointments;
  }

  statusCount(row: LoadRow, key: StatusKey): number {
    return row[key];
  }

  segmentWidth(row: LoadRow, key: StatusKey): number {
    const max = this.maxDoctorAppointments();
    return max ? (this.statusCount(row, key) / max) * 100 : 0;
  }

  utilizationLabel(row: LoadRow): string {
    const load = this.percent(row);
    return load >= 80 ? 'High' : load >= 50 ? 'Moderate' : 'Available';
  }

  downloadReport(): void {
    if (!this.validateFilters()) return;
    // Keep the table and chart in sync when a user downloads directly after changing filters.
    this.loadReport();
    this.downloading.set(true);
    this.http.get(`${API}/reports/doctor-load/download/?${this.queryString()}`, { responseType: 'blob' }).subscribe({
      next: (file) => {
        const url = URL.createObjectURL(file);
        const link = document.createElement('a');
        link.href = url;
        link.download = `clinic-report-${this.dateFrom()}-${this.dateTo()}.xlsx`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        this.downloading.set(false);
      },
      error: (err) => {
        this.errorMessage.set(errorText(err, 'Could not download the Excel report. Please try again.'));
        this.downloading.set(false);
      }
    });
  }
}
