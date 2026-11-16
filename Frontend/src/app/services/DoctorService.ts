import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { environment } from '../../environments/environment';

const API = environment.apiUrl;

@Injectable({ providedIn: 'root' })
export class DoctorService {
  private http = inject(HttpClient);

  getDoctors() {
    return this.http.get<any[]>(`${API}/doctors/`);
  }
  getFreeSlots() {
    return this.http.get<any[]>(`${API}/free-slots/`);
  }

  bookAppointment(slotId: number, reason: string) {
    return this.http.post<{ appointment_id: number; status: string; detail: string }>(
      `${API}/appointments/`,
      { slot_id: slotId, reason }
    );
  }
}
