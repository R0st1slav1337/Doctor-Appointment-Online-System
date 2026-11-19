import { Injectable, inject, signal } from '@angular/core';
import { HttpClient, HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { CanActivateFn, Router } from '@angular/router';
import { catchError, tap, throwError } from 'rxjs';
import { environment } from '../../environments/environment';

const API = environment.apiUrl;

export interface Session {
  token: string;
  email: string;
  role: string;
}

export interface RegisterForm {
  full_name: string;
  email: string;
  birth_date: string;
  phone_country: string;
  phone: string;
  password: string;
}

@Injectable({ providedIn: 'root' })
export class AuthService {
  private http = inject(HttpClient);

  token = signal<string | null>(localStorage.getItem('token'));
  email = signal<string | null>(localStorage.getItem('email'));
  role = signal<string | null>(localStorage.getItem('role'));

  isLoggedIn() {
    return this.token() !== null;
  }

  private saveSession(res: Session) {
    localStorage.setItem('token', res.token);
    localStorage.setItem('email', res.email);
    localStorage.setItem('role', res.role);
    this.token.set(res.token);
    this.email.set(res.email);
    this.role.set(res.role);
  }

  login(email: string, password: string) {
    return this.http
      .post<Session>(`${API}/login/`, { email, password })
      .pipe(tap((res) => this.saveSession(res)));
  }

  register(form: RegisterForm) {
    return this.http
      .post<Session>(`${API}/register/`, form)
      .pipe(tap((res) => this.saveSession(res)));
  }

  logout() {
    const token = this.token();
    if (token) {
      this.http
        .post(`${API}/logout/`, {}, { headers: { Authorization: `Token ${token}` } })
        .subscribe({ error: () => {} });
    }
    this.clearSession();
  }

  changePassword(oldPassword: string, newPassword: string) {
    return this.http
      .post<Session>(`${API}/me/password/`, { old_password: oldPassword, new_password: newPassword })
      .pipe(tap((res) => this.saveSession(res)));
  }

  clearSession() {
    localStorage.removeItem('token');
    localStorage.removeItem('email');
    localStorage.removeItem('role');
    this.token.set(null);
    this.email.set(null);
    this.role.set(null);
  }
}

// Adds "Authorization: Token ..." to every request to our API, so later pages do not need to care about it.
// Week 12 - Amina: if the server answers 401 to a request that HAD a token, the token has expired (24 hours)
// or was deleted (log out on another device, password change). Then the session is cleared here and the
// user goes to the login page with a message, instead of seeing broken pages.
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  const router = inject(Router);
  const token = localStorage.getItem('token');
  const isOurApi = req.url.startsWith(API);
  if (token && isOurApi && !req.headers.has('Authorization')) {
    req = req.clone({ setHeaders: { Authorization: `Token ${token}` } });
  }
  return next(req).pipe(
    catchError((err: HttpErrorResponse) => {
      const isLogout = req.url.startsWith(`${API}/logout/`);
      if (err.status === 401 && token && isOurApi && !isLogout) {
        auth.clearSession();
        router.navigate(['/login'], { queryParams: { expired: 1 } });
      }
      return throwError(() => err);
    })
  );
};

// Closes a page for everybody except the listed roles. The backend still checks the role too.
export function roleGuard(...roles: string[]): CanActivateFn {
  return () => {
    const auth = inject(AuthService);
    const router = inject(Router);
    if (!auth.isLoggedIn()) {
      return router.createUrlTree(['/login']);
    }
    if (!roles.includes(auth.role() ?? '')) {
      return router.createUrlTree(['/']);
    }
    return true;
  };
}