import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { environment } from '../../../environments/environment';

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
  totalBooked = computed(() => this.rows().reduce((sum, row) => sum + row.booked_appointments, 0));
  totalSlots = computed(() => this.rows().reduce((sum, row) => sum + row.total_slots, 0));
  averageLoad = computed(() => this.totalSlots()
    ? Math.round((this.totalBooked() / this.totalSlots()) * 100)
    : 0);
  busiestDoctor = computed(() => [...this.rows()].sort((a, b) => this.percent(b) - this.percent(a))[0] ?? null);

  ngOnInit(): void {
    this.http.get<LoadRow[]>(`${API}/reports/doctor-load/`).subscribe({
      next: (rows) => { this.rows.set(rows); this.loading.set(false); },
      error: () => { this.errorMessage.set('Не удалось загрузить отчет. Попробуйте обновить страницу.'); this.loading.set(false); }
    });
  }

  percent(row: LoadRow): number {
    return row.total_slots ? Math.min(100, Math.round((100 * row.booked_appointments) / row.total_slots)) : 0;
  }

  utilizationLabel(row: LoadRow): string {
    const load = this.percent(row);
    return load >= 80 ? 'Высокая' : load >= 50 ? 'Средняя' : 'Свободная';
  }
}
