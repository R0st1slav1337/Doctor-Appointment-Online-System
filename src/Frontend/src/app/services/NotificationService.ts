import { Injectable, computed, effect, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { EMPTY, catchError, switchMap, timer } from 'rxjs';
import { AuthService } from './AuthService';
import { environment } from '../../environments/environment';

export interface PatientNotification {
  notification_id: number;
  appointment_id: number;
  kind: 'rebooked' | 'cancelled' | 'reminder';
  message: string;
  created_at: string;
  read_at: string | null;
}

@Injectable({ providedIn: 'root' })
export class NotificationService {
  private http = inject(HttpClient);
  private auth = inject(AuthService);
  private url = `${environment.apiUrl}/me/notifications/`;
  items = signal<PatientNotification[]>([]);
  error = signal('');
  unread = computed(() => this.items().filter(n => !n.read_at).length);

  constructor() {
    effect(onCleanup => {
      const token = this.auth.token();
      const role = this.auth.role();
      this.items.set([]);
      this.error.set('');
      if (!token || role !== 'patient') return;
      const sub = timer(0, 30000).pipe(
        switchMap(() => this.http.get<PatientNotification[]>(this.url).pipe(
          catchError(() => {
            this.error.set('Could not load notifications.');
            return EMPTY;
          })
        ))
      ).subscribe(items => {
        this.items.set(items);
        this.error.set('');
      });
      onCleanup(() => sub.unsubscribe());
    });
  }

  markRead(id: number) {
    const token = this.auth.token();
    this.http.post(`${this.url}${id}/read/`, {}).subscribe({
      next: () => {
        if (this.auth.token() !== token) return;
        this.items.update(items => items.map(n =>
          n.notification_id === id ? { ...n, read_at: n.read_at ?? new Date().toISOString() } : n));
      },
      error: () => {
        if (this.auth.token() === token) this.error.set('Could not mark notification as read.');
      }
    });
  }
}
