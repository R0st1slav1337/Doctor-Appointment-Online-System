import { TranslatePipe } from '../../i18n/translate.pipe';
import {
  Component,
  inject,
  OnInit,
  OnDestroy,
  signal,
  computed
} from '@angular/core';

import {
  ActivatedRoute,
  RouterLink
} from '@angular/router';

import {
  Subscription,
  switchMap,
  map,
  catchError,
  of
} from 'rxjs';

import { DoctorService } from '../../services/DoctorService';
import { errorText } from '../../services/http-errors';

// Week 13 - Gulsezim
// Public professional profile for patients.

@Component({
  selector: 'app-doctor-profile',
  standalone: true,
  imports: [TranslatePipe, RouterLink],
  templateUrl: './doctor-profile.html',
  styleUrl: './doctor-profile.css'
})
export class DoctorProfile implements OnInit, OnDestroy {

  private route = inject(ActivatedRoute);
  private doctorService = inject(DoctorService);
  private subscription?: Subscription;

  doctor = signal<any | null>(null);
  loading = signal(true);
  errorMessage = signal('');

  // Week 14 - Rostislav: the professional information comes from the database (GET /api/doctors/).
  // null = the administrator has not filled in anything yet.
  profile = computed(() => {
    const d = this.doctor();
    if (!d || (d.experience_years == null && !d.education && !d.languages && !d.biography)) {
      return null;
    }
    return {
      experience: d.experience_years as number | null,
      education: d.education as string | null,
      languages: ((d.languages as string | null) ?? '')
        .split(',').map(language => language.trim()).filter(language => language),
      biography: d.biography as string | null
    };
  });

  ngOnInit(): void {
    this.subscription = this.route.paramMap.pipe(
      switchMap(params => {
        this.loading.set(true);
        this.errorMessage.set('');
        this.doctor.set(null);

        const doctorId = Number(params.get('id'));

        if (!Number.isInteger(doctorId) || doctorId <= 0) {
          this.errorMessage.set('Doctor not found.');
          return of(null);
        }

        return this.doctorService.getDoctors().pipe(
          map(doctors =>
            doctors.find(
              doctor => Number(doctor.doctor_id) === doctorId
            ) ?? null
          ),
          catchError((err) => {
            this.errorMessage.set(
              errorText(err, 'Could not load doctor information.')
            );
            return of(null);
          })
        );
      })
    ).subscribe(doctor => {
      this.doctor.set(doctor);
      this.loading.set(false);

      if (!doctor && !this.errorMessage()) {
        this.errorMessage.set('Doctor not found.');
      }
    });
  }

  getInitials(name: string): string {
    return name
      .replace(/^Dr\.\s*/i, '')
      .trim()
      .split(/\s+/)
      .slice(0, 2)
      .map(word => word.charAt(0).toUpperCase())
      .join('');
  }

  ngOnDestroy(): void {
    this.subscription?.unsubscribe();
  }
}