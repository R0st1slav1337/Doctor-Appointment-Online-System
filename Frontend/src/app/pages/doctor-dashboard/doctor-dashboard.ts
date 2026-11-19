
// Week 12 - Gulsezim
// Doctor Dashboard: today's patients, appointment results and leave requests.

import { Component, inject, OnInit, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { environment } from '../../../environments/environment';

const API = environment.apiUrl;

interface Visit {
  appointment_id: number;
  patient_name: string;
  reason: string | null;
  status: string;
  slot_date: string;
  start_time: string;
  end_time: string;
}

interface LeaveRequest {
  request_id: number;
  start_date: string;
  end_date: string;
  reason: string;
  status: string;
}

@Component({
  selector: 'app-doctor-dashboard',
  standalone: true,
  imports: [FormsModule],
  templateUrl: './doctor-dashboard.html',
  styleUrl: './doctor-dashboard.css'
})
export class DoctorDashboard implements OnInit {
  private http = inject(HttpClient);

  doctorName = signal('');
  appointments = signal<Visit[]>([]);
  leaveRequests = signal<LeaveRequest[]>([]);
  errorMessage = signal('');
  successMessage = signal('');
  busy = signal(false);

  startDate = '';
  endDate = '';
  reason = 'vacation';

  today = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Almaty',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit'
  }).format(new Date());

  ngOnInit() {
    this.load();
  }

  // Week 12 - Gulsezim: load the doctor's patients and leave requests.
  load() {
    this.http.get<{
      doctor_name: string;
      appointments: Visit[]
    }>(`${API}/doctor/today/`).subscribe({
      next: data => {
        this.doctorName.set(data.doctor_name);
        this.appointments.set(data.appointments);
      },
      error: err => {
        this.errorMessage.set(
          err.error?.detail ?? 'Could not load patients.'
        );
      }
    });

    this.http.get<LeaveRequest[]>(`${API}/doctor/leave/`).subscribe({
      next: rows => this.leaveRequests.set(rows),
      error: err => {
        this.errorMessage.set(
          err.error?.detail ?? 'Could not load leave requests.'
        );
      }
    });
  }

  // Week 12 - Gulsezim: mark a visit completed or no-show.
  mark(appointmentId: number, status: 'completed' | 'no_show') {
    this.errorMessage.set('');
    this.successMessage.set('');
    this.busy.set(true);

    this.http.post(`${API}/doctor/appointments/mark/`, {
      appointment_id: appointmentId,
      status
    }).subscribe({
      next: () => {
        this.busy.set(false);
        this.successMessage.set('Appointment updated.');
        this.load();
      },
      error: err => {
        this.busy.set(false);
        this.errorMessage.set(
          err.error?.detail ?? 'Could not update appointment.'
        );
      }
    });
  }

  // Week 12 - Gulsezim: send a leave request to the administrator.
  requestLeave() {
    this.errorMessage.set('');
    this.successMessage.set('');

    if (!this.startDate || !this.endDate || this.endDate < this.startDate) {
      this.errorMessage.set('Choose valid leave dates.');
      return;
    }

    this.busy.set(true);

    this.http.post(`${API}/doctor/leave/`, {
      start_date: this.startDate,
      end_date: this.endDate,
      reason: this.reason
    }).subscribe({
      next: () => {
        this.busy.set(false);
        this.successMessage.set('Request sent to administrator.');
        this.startDate = '';
        this.endDate = '';
        this.load();
      },
      error: err => {
        this.busy.set(false);
        this.errorMessage.set(
          err.error?.detail ?? 'Could not send request.'
        );
      }
    });
  }
}
