import { Component, inject, OnInit, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { environment } from '../../../environments/environment';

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
  doctor_name: string;
  slot_date: string;
  start_time: string;
  old_slot_date: string | null;
  old_start_time: string | null;
}

// Week 13 - Amina: change history of appointments (audit log), admin only.
// The rows are written by the database trigger trg_appointments_audit; the site can only read them,
// so nobody can hide a change from this page.
@Component({
  selector: 'app-admin-audit',
  standalone: true,
  imports: [FormsModule, DatePipe],
  templateUrl: './admin-audit.html',
  styleUrl: './admin-audit.css'
})
export class AdminAudit implements OnInit {
  private http = inject(HttpClient);

  rows = signal<HistoryRow[]>([]);
  loading = signal(true);
  errorMessage = signal('');
  appointmentFilter = '';
  shownFilter = signal('');

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    const id = this.appointmentFilter.trim();
    if (id && !/^\d+$/.test(id)) {
      this.errorMessage.set('Appointment number must be a number.');
      return;
    }
    this.loading.set(true);
    this.errorMessage.set('');
    const params: Record<string, string> = id ? { appointment_id: id } : {};
    this.http.get<HistoryRow[]>(`${API}/admin/audit/`, { params }).subscribe({
      next: (rows) => {
        this.rows.set(rows);
        this.shownFilter.set(id);
        this.loading.set(false);
      },
      error: () => {
        this.errorMessage.set('Could not load the change history. Please try again.');
        this.loading.set(false);
      }
    });
  }

  showAll(): void {
    this.appointmentFilter = '';
    this.load();
  }

  showOne(appointmentId: number): void {
    this.appointmentFilter = String(appointmentId);
    this.load();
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
