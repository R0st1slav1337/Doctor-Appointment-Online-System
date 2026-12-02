import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { environment } from '../../../environments/environment';
import { errorText } from '../../services/http-errors';

const API = environment.apiUrl;

interface LoadRow {
  doctor_id: number;
  doctor_name: string;
  booked_appointments: number;
  total_slots: number;
}

@Component({
  selector: 'app-reports',
  standalone: true,
  templateUrl: './reports.html',
  styleUrl: './reports.css'
})
export class Reports implements OnInit {
  private http = inject(HttpClient);

  rows = signal<LoadRow[]>([]);
  errorMessage = signal('');
  loading = signal(true);
  downloading = signal(false);
  totalBooked = computed(() => this.rows().reduce((sum, row) => sum + row.booked_appointments, 0));
  totalSlots = computed(() => this.rows().reduce((sum, row) => sum + row.total_slots, 0));
  averageLoad = computed(() => this.totalSlots()
    ? Math.round((this.totalBooked() / this.totalSlots()) * 100)
    : 0);
  busiestDoctor = computed(() => [...this.rows()].sort((a, b) => this.percent(b) - this.percent(a))[0] ?? null);

  ngOnInit(): void {
    this.http.get<LoadRow[]>(`${API}/reports/doctor-load/`).subscribe({
      next: (rows) => { this.rows.set(rows); this.loading.set(false); },
      error: (err) => { this.errorMessage.set(errorText(err, 'Could not load the report. Please try again.')); this.loading.set(false); }
    });
  }

  percent(row: LoadRow): number {
    return row.total_slots ? Math.min(100, Math.round((100 * row.booked_appointments) / row.total_slots)) : 0;
  }

  utilizationLabel(row: LoadRow): string {
    const load = this.percent(row);
    return load >= 80 ? 'High' : load >= 50 ? 'Moderate' : 'Available';
  }

  downloadReport(): void {
    this.downloading.set(true);
    this.http.get(`${API}/reports/doctor-load/download/`, { responseType: 'blob' }).subscribe({
      next: (file) => {
        const url = URL.createObjectURL(file);
        const link = document.createElement('a');
        link.href = url;
        link.download = 'doctor-workload-report.xlsx';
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
