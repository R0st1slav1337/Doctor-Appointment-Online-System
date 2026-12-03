import { TranslatePipe } from '../../i18n/translate.pipe';
import { Component, inject, OnDestroy, OnInit, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { AuthService } from '../../services/AuthService';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [TranslatePipe, FormsModule, RouterLink],
  templateUrl: './login.html',
  styleUrl: './login.css'
})
export class Login implements OnInit, OnDestroy {
  private auth = inject(AuthService);
  private router = inject(Router);
  private route = inject(ActivatedRoute);

  email = '';
  password = '';
  errorMessage = signal('');
  infoMessage = signal('');
  loading = signal(false);

  // Week 12 - Amina: after 5 wrong attempts per minute the server answers 429 Too Many Requests.
  // The page shows how many seconds are left and keeps the button disabled until then.
  waitSeconds = signal(0);
  private timer: ReturnType<typeof setInterval> | null = null;

  ngOnInit(): void {
    // the interceptor sends here with ?expired=1 when the server says the token is no longer valid
    if (this.route.snapshot.queryParamMap.get('expired')) {
      this.infoMessage.set('Your session has expired. Please log in again.');
    }
  }

  ngOnDestroy(): void {
    this.stopTimer();
  }

  submit() {
    if (this.waitSeconds() > 0) {
      return;
    }
    this.errorMessage.set('');
    this.infoMessage.set('');
    this.loading.set(true);
    this.auth.login(this.email, this.password).subscribe({
      next: () => {
        this.loading.set(false);
        this.router.navigate(['/']);
      },
      error: (err: HttpErrorResponse) => {
        this.loading.set(false);
        if (err.status === 401) {
          this.errorMessage.set('Invalid email or password.');
        } else if (err.status === 403) {
          this.errorMessage.set(err.error?.detail ?? 'Your account is deactivated.');
        } else if (err.status === 429) {
          this.startWait(this.retryAfter(err));
        } else {
          this.errorMessage.set('Failed to connect to the server.');
        }
      }
    });
  }

  // seconds from the Retry-After header (or from the text "... available in 37 seconds"), 60 if unknown
  private retryAfter(err: HttpErrorResponse): number {
    const header = Number(err.headers?.get('Retry-After'));
    if (header > 0) {
      return Math.ceil(header);
    }
    const match = /(\d+)\s*second/.exec(String(err.error?.detail ?? ''));
    return match ? Number(match[1]) : 60;
  }

  private startWait(seconds: number) {
    this.stopTimer();
    this.waitSeconds.set(seconds);
    this.timer = setInterval(() => {
      const left = this.waitSeconds() - 1;
      this.waitSeconds.set(Math.max(left, 0));
      if (left <= 0) {
        this.stopTimer();
      }
    }, 1000);
  }

  private stopTimer() {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }
}
