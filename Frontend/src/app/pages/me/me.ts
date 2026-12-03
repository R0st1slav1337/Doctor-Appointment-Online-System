import { TranslationService } from '../../i18n/translation.service';
import { TranslatePipe } from '../../i18n/translate.pipe';
import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { NotificationService } from '../../services/NotificationService';
import { AuthService } from '../../services/AuthService';
import { PhoneCountry, PhoneService } from '../../services/PhoneService';
import { environment } from '../../../environments/environment';
import { errorText } from '../../services/http-errors';

const API = environment.apiUrl;

interface Contacts {
  full_name: string;
  email: string;
  phone: string; // E.164: +77011234567
  phone_country: PhoneCountry;
  birth_date: string;
}

interface Profile {
  email: string;
  role: string;
  contacts?: Contacts; // only for a patient
  doctor?: { full_name: string; specialty: string; room_number: string | null };
}

interface Appointment {
  appointment_id: number;
  status: string;
  rebooking_status: string | null;
  reason: string | null;
  slot_date: string;
  start_time: string;
  end_time: string;
  doctor_id: number;
  doctor_name: string;
  specialty: string;
  room_number: string | null;
  my_rating: number | null;
  my_review: string | null;
}

interface FreeSlot {
  doctor_name: string;
  specialty: string;
  slot_id: number;
  doctor_id: number;
  slot_date: string;
  start_time: string;
  end_time: string;
}

@Component({
  selector: 'app-me',
  standalone: true,
  imports: [TranslatePipe, FormsModule, DatePipe],
  templateUrl: './me.html',
  styleUrl: './me.css'
})
export class Me implements OnInit {
  private readonly translation = inject(TranslationService);
  private http = inject(HttpClient);
  private auth = inject(AuthService);
  phones = inject(PhoneService);
  notifications = inject(NotificationService);
  choosingAlternative = signal(false);

  profile = signal<Profile | null>(null);
  profileLoading = signal(true);
  profileError = signal('');
  appointments = signal<Appointment[]>([]);
  appointmentNotice = signal('');
  appointmentError = signal('');
  cancellingAppointmentId = signal<number | null>(null);
  respondingRebookingId = signal<number | null>(null);
  // reschedule (only to another time of the same doctor)
  reschedulingId = signal<number | null>(null);
  rescheduleSlots = signal<FreeSlot[]>([]);
  rescheduleLoading = signal(false);
  savingReschedule = signal(false);
  newSlotId: number | null = null;
  // Week 14 - Rostislav: edit the reason for the visit (only own future booked appointment)
  editingReasonId = signal<number | null>(null);
  editReasonText = '';
  savingReason = signal(false);
  
  countries = signal<PhoneCountry[]>([]);

  // Week 14 - Amina: edit own profile (name, phone with country, date of birth).
  // The same checks as at registration; the server checks everything again (and the phone is unique).
  editingProfile = signal(false);
  savingProfile = signal(false);
  editFullName = '';
  editBirthDate = '';
  editCountry = 'KZ';
  editPhone = '';
  profileEditError = signal('');
  profileSaved = signal(false);
  today = new Date().toISOString().slice(0, 10); // the latest possible date of birth (max of the date input)

  // change password
  oldPassword = '';
  newPassword = '';
  newPassword2 = '';
  passwordError = signal('');
  passwordSaved = signal(false);
  savingPassword = signal(false);
  reviewRatings: Record<number, number> = {};
  reviewComments: Record<number, string> = {};
  submittingReviewId = signal<number | null>(null);
  reviewError = signal('');
  reviewNotice = signal('');

  contacts = computed(() => this.profile()?.contacts);

  ngOnInit(): void {
    this.loadProfile();
  }

  loadProfile(): void {
    this.profileLoading.set(true);
    this.profileError.set('');
    this.http.get<Profile>(`${API}/me/profile/`).subscribe({
      next: (p) => {
        this.profileLoading.set(false);
        this.profile.set(p);
        if (p.role === 'patient') {
          this.loadAppointments();
          this.phones.countries$.subscribe((list) => this.countries.set(list));
        }
      },
      error: (error) => {
        this.profileLoading.set(false);
        if (error.status === 401) {
          // Week 12 - Amina: the auth interceptor already cleared the session and opened the login page
          // with the "session expired" message - nothing else to do here
          return;
        }
        this.profileError.set(errorText(error, 'Could not load your profile. Your login is still saved; please retry.'));
      }
    });
  }

  private loadAppointments() {
    this.http.get<Appointment[]>(`${API}/me/appointments/`).subscribe({
      next: (list) => this.appointments.set(list),
      error: (err) => this.appointmentError.set(errorText(err, 'Could not load your appointments. Please reload the page.'))
    });
  }

  submitReview(appointmentId: number): void {
    this.reviewError.set('');
    this.reviewNotice.set('');
    this.submittingReviewId.set(appointmentId);
    this.http.post<{ detail: string }>(`${API}/me/reviews/`, {
      appointment_id: appointmentId,
      rating: this.reviewRatings[appointmentId],
      comment: this.reviewComments[appointmentId]
    }).subscribe({
      next: (result) => {
        this.reviewNotice.set(result.detail);
        this.submittingReviewId.set(null);
        this.loadAppointments();
      },
      error: (err) => {
        this.reviewError.set(errorText(err, 'Could not submit your review. Please try again.'));
        this.submittingReviewId.set(null);
      }
    });
  }

  respondToRebooking(appointmentId: number, decision: 'approve' | 'decline') {
    if (decision === 'decline' && !window.confirm(this.translation.translate('Decline this proposed appointment?'))) return;
    this.appointmentNotice.set('');
    this.appointmentError.set('');
    this.respondingRebookingId.set(appointmentId);
    this.http.post<{ detail: string }>(`${API}/me/appointments/rebooking/`, { appointment_id: appointmentId, decision }).subscribe({
      next: (result) => {
        this.respondingRebookingId.set(null);
        this.appointmentNotice.set(result.detail);
        this.loadAppointments();
      },
      error: (err) => {
        this.respondingRebookingId.set(null);
        this.appointmentError.set(errorText(err, 'Could not save your decision.'));
      }
    });
  }

  cancelAppointment(appointmentId: number) {
    if (!window.confirm(this.translation.translate('Cancel this appointment?'))) return;
    this.appointmentNotice.set('');
    this.appointmentError.set('');
    this.cancellingAppointmentId.set(appointmentId);
    this.http.post(`${API}/me/appointments/cancel/`, { appointment_id: appointmentId }).subscribe({
      next: () => {
        this.cancellingAppointmentId.set(null);
        this.appointmentNotice.set('Your appointment was cancelled.');
        this.loadAppointments();
      },
      error: (err) => {
        this.cancellingAppointmentId.set(null);
        this.appointmentError.set(errorText(err, 'Failed to cancel the appointment.'));
      }
    });
  }

  // Week 14 - Rostislav: the reason can be changed while the appointment is booked and in the future.
  // The server checks it again.
  canEditReason(a: Appointment): boolean {
    return this.isUpcomingBooked(a);
  }

  // Week 14 - Rostislav: a visit that has already started cannot be cancelled (the server checks it too)
  isUpcomingBooked(a: Appointment): boolean {
    return a.status === 'booked' && new Date(`${a.slot_date}T${a.start_time}`) > new Date();
  }

  startEditReason(a: Appointment) {
    this.appointmentNotice.set('');
    this.appointmentError.set('');
    this.closeReschedule();
    this.editReasonText = a.reason ?? '';
    this.editingReasonId.set(a.appointment_id);
  }

  closeEditReason() {
    this.editingReasonId.set(null);
    this.editReasonText = '';
  }

  saveReason(appointmentId: number) {
    this.savingReason.set(true);
    this.http.post<{ detail: string }>(`${API}/me/appointments/reason/`, {
      appointment_id: appointmentId,
      reason: this.editReasonText
    }).subscribe({
      next: (res) => {
        this.savingReason.set(false);
        this.closeEditReason();
        this.appointmentNotice.set(res.detail);
        this.loadAppointments();
      },
      error: (err) => {
        this.savingReason.set(false);
        this.appointmentError.set(errorText(err, 'Could not save the reason. Please try again.'));
      }
    });
  }

  /** Only a booked appointment in the future can be moved. */
  canReschedule(a: Appointment): boolean {
    return (a.status === 'booked' || (a.status === 'pending' && a.rebooking_status === 'pending')) && new Date(`${a.slot_date}T${a.start_time}`) > new Date();
  }

  startReschedule(a: Appointment) {
    this.closeEditReason();
    this.appointmentNotice.set('');
    this.appointmentError.set('');
    this.newSlotId = null;
    this.rescheduleSlots.set([]);
    this.reschedulingId.set(a.appointment_id);
    this.choosingAlternative.set(a.status === 'pending');
    this.rescheduleLoading.set(true);
    this.http.get<FreeSlot[]>(`${API}/free-slots/`).subscribe({
      next: (slots) => {
        this.rescheduleLoading.set(false);
        this.rescheduleSlots.set(slots.filter((s) => a.status === 'pending' ? s.specialty === a.specialty : s.doctor_id === a.doctor_id));
      },
      error: (err) => {
        this.rescheduleLoading.set(false);
        this.appointmentError.set(errorText(err, 'Could not load free times. Please try again.'));
      }
    });
  }

  closeReschedule() {
    this.reschedulingId.set(null);
    this.newSlotId = null;
  }

  confirmReschedule(appointmentId: number) {
    if (this.newSlotId === null) return;
    this.savingReschedule.set(true);
    this.appointmentError.set('');
    this.http
      .post<{ detail: string }>(`${API}/me/appointments/${this.choosingAlternative() ? 'alternative' : 'reschedule'}/`, {
        appointment_id: appointmentId,
        new_slot_id: this.newSlotId
      })
      .subscribe({
        next: (res) => {
          this.savingReschedule.set(false);
          this.closeReschedule();
          this.appointmentNotice.set(res.detail);
          this.loadAppointments();
        },
        error: (err) => {
          this.savingReschedule.set(false);
          this.appointmentError.set(errorText(err, 'Failed to reschedule the appointment.'));
        }
      });
  }

  phoneText(c: Contacts): string {
    return this.phones.formatStored(c.phone_country, c.phone);
  }

  editCountryObj(): PhoneCountry | undefined {
    return this.countries().find((c) => c.country_code === this.editCountry);
  }

  startEditProfile() {
    const c = this.contacts();
    if (!c) {
      return;
    }
    this.editFullName = c.full_name;
    this.editBirthDate = c.birth_date;
    this.editCountry = c.phone_country.country_code;
    this.editPhone = c.phone.slice(c.phone_country.dial_code.length + 1); // without "+" and the code
    this.profileEditError.set('');
    this.profileSaved.set(false);
    this.editingProfile.set(true);
  }

  cancelEditProfile() {
    this.editingProfile.set(false);
    this.profileEditError.set('');
  }

  saveProfile() {
    this.profileEditError.set('');
    // the same checks as on the registration page - only to show the error earlier
    if (!this.editFullName.trim()) {
      this.profileEditError.set('Enter the full name (up to 120 characters).');
      return;
    }
    if (!this.editBirthDate || this.editBirthDate < '1900-01-01' || this.editBirthDate > this.today) {
      this.profileEditError.set('The date of birth must be between 1900 and today.');
      return;
    }
    const c = this.editCountryObj();
    if (c && !this.phones.isValidLength(c, this.editPhone)) {
      this.profileEditError.set(`For ${c.name} enter ${this.phones.lengthText(c)} digits without the country code.`);
      return;
    }
    this.savingProfile.set(true);
    this.http
      .patch<Profile>(`${API}/me/profile/`, {
        full_name: this.editFullName.trim(),
        birth_date: this.editBirthDate,
        phone_country: this.editCountry,
        phone: this.phones.digits(this.editPhone)
      })
      .subscribe({
        next: (p) => {
          this.savingProfile.set(false);
          this.profile.set(p);
          this.editingProfile.set(false);
          this.profileSaved.set(true);
        },
        error: (err) => {
          this.savingProfile.set(false);
          this.profileEditError.set(errorText(err, 'Could not save your profile. Please try again.'));
        }
      });
  }

  changePassword() {
    this.passwordError.set('');
    this.passwordSaved.set(false);
    if (this.newPassword !== this.newPassword2) {
      this.passwordError.set('New passwords do not match.');
      return;
    }
    this.savingPassword.set(true);
    this.auth.changePassword(this.oldPassword, this.newPassword).subscribe({
      next: () => {
        this.savingPassword.set(false);
        this.passwordSaved.set(true);
        this.oldPassword = this.newPassword = this.newPassword2 = '';
      },
      error: (err) => {
        this.savingPassword.set(false);
        this.passwordError.set(errorText(err, 'Failed to change the password.'));
      }
    });
  }
}
