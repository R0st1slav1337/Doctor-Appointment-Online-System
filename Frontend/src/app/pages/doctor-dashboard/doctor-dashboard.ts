import { TranslatePipe } from '../../i18n/translate.pipe';
// Week 12 - Gulsezim
// Doctor Dashboard: today's patients, appointment results and leave requests.

import { Component, inject, OnInit, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { environment } from '../../../environments/environment';
import { errorText } from '../../services/http-errors';
import { TranslationService } from '../../i18n/translation.service';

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

// Week 14 - Rostislav: appointments of one chosen day (tomorrow by default)
interface DayResponse {
  date: string;   // the shown day, YYYY-MM-DD
  today: string;  // today in the clinic's time zone
  appointments: Visit[];
}

@Component({
  selector: 'app-doctor-dashboard',
  standalone: true,
  imports: [TranslatePipe, FormsModule],
  templateUrl: './doctor-dashboard.html',
  styleUrl: './doctor-dashboard.css'
})
export class DoctorDashboard implements OnInit {
  private http = inject(HttpClient);
  private translation = inject(TranslationService);

  doctorName = signal('');
  appointments = signal<Visit[]>([]);
  leaveRequests = signal<LeaveRequest[]>([]);
  errorMessage = signal('');
  successMessage = signal('');
  busy = signal(false);
  // Week 14 - Rostislav: "Appointments by day" block
  dayDate = signal('');
  serverToday = signal('');
  dayAppointments = signal<Visit[]>([]);
  dayLoading = signal(false);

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
    this.loadDay();   // Week 14 - Rostislav: tomorrow first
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
          errorText(err, 'Could not load patients.')
        );
      }
    });

    this.http.get<LeaveRequest[]>(`${API}/doctor/leave/`).subscribe({
      next: rows => this.leaveRequests.set(rows),
      error: err => {
        this.errorMessage.set(
          errorText(err, 'Could not load leave requests.')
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
        this.loadDay(this.dayDate());   // Week 14 - Rostislav: the shown day may be today
      },
      error: err => {
        this.busy.set(false);
        this.errorMessage.set(
          errorText(err, 'Could not update appointment.')
        );
      }
    });
  }

  // Week 14 - Rostislav: appointments of one day. Without a date the server returns tomorrow.
  loadDay(day?: string) {
    this.dayLoading.set(true);
    const params: Record<string, string> = day ? { date: day } : {};
    this.http.get<DayResponse>(`${API}/doctor/day/`, { params }).subscribe({
      next: data => {
        this.dayDate.set(data.date);
        this.serverToday.set(data.today);
        this.dayAppointments.set(data.appointments);
        this.dayLoading.set(false);
      },
      error: err => {
        this.dayLoading.set(false);
        this.errorMessage.set(
          errorText(err, 'Could not load the appointments of this day.')
        );
      }
    });
  }

  // Week 14 - Rostislav: previous / next day
  shiftDay(days: number) {
    if (this.dayDate()) {
      this.loadDay(this.addDays(this.dayDate(), days));
    }
  }

  isTomorrow(): boolean {
    return !!this.serverToday() && this.dayDate() === this.addDays(this.serverToday(), 1);
  }

  // "Tomorrow, Monday 30 November" in the chosen language (Week 14 - Rostislav)
  dayLabel(): string {
    const day = this.dayDate();
    const today = this.serverToday();
    if (!day) {
      return '';
    }
    const name = this.translation.formatDate(day, { weekday: 'long', day: 'numeric', month: 'long' });
    const word = day === today ? 'Today'
      : day === this.addDays(today, 1) ? 'Tomorrow'
      : day === this.addDays(today, -1) ? 'Yesterday'
      : '';
    return word ? `${this.translation.translate(word)}, ${name}` : name;
  }

  // Week 14 - Rostislav: a booked visit that has already ended can be marked on any day,
  // not only today (before, yesterday's visits stayed "booked" for ever). The server checks it again.
  canMark(visit: Visit): boolean {
    return visit.status === 'booked' && new Date(`${visit.slot_date}T${visit.end_time}`) <= new Date();
  }

  // dates are YYYY-MM-DD strings; UTC is used only to count days, so the time zone never shifts the date
  private addDays(day: string, days: number): string {
    const d = new Date(`${day}T00:00:00Z`);
    d.setUTCDate(d.getUTCDate() + days);
    return d.toISOString().slice(0, 10);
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
          errorText(err, 'Could not send request.')
        );
      }
    });
  }
}