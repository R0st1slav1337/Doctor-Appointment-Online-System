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
  expires_at?: string; // Week 14 - Amina: when the server stops accepting the token (24 hours after login)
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
  // Week 14 - Amina: true when an old session was found expired; the login page then explains why
  sessionExpired = signal(false);

  constructor() {
    // the site was opened again after the token expired: forget the old login at once,
    // so the menu does not show "logged in" while every request would fail
    if (this.isExpired()) {
      this.clearSession();
      this.sessionExpired.set(true);
    }
  }

  isLoggedIn() {
    return this.token() !== null;
  }

  /** The token's expiry time has passed (known from the login answer). The server checks it too. */
  isExpired(): boolean {
    const expires = localStorage.getItem('expires_at');
    return !!expires && new Date(expires).getTime() <= Date.now();
  }

  private saveSession(res: Session) {
    localStorage.setItem('token', res.token);
    localStorage.setItem('email', res.email);
    localStorage.setItem('role', res.role);
    if (res.expires_at) {
      localStorage.setItem('expires_at', res.expires_at);
    } else {
      localStorage.removeItem('expires_at');
    }
    this.sessionExpired.set(false);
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
    localStorage.removeItem('expires_at');
    this.token.set(null);
    this.email.set(null);
    this.role.set(null);
  }
}

/** Week 14 - Amina: the page to return to after login; only our own paths (no "//evil.com"). */
export function safeReturnUrl(url: string | null | undefined): string {
  if (!url || !url.startsWith('/') || url.startsWith('//') || url.startsWith('/login')) {
    return '/';
  }
  return url;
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
      // Week 14 - Amina: a wrong password on the login page is also 401, but that is not an expired session
      const noRedirect = ['/logout/', '/login/', '/register/'].some((path) => req.url.startsWith(API + path));
      if (err.status === 401 && token && isOurApi && !noRedirect) {
        auth.clearSession();
        const returnUrl = safeReturnUrl(router.url);
        router.navigate(['/login'], { queryParams: { expired: 1, ...(returnUrl !== '/' ? { returnUrl } : {}) } });
      }
      return throwError(() => err);
    })
  );
};

// Closes a page for everybody except the listed roles. The backend still checks the role too.
// Week 14 - Amina: an expired session is also sent to the login page (with the message),
// and after login the user comes back to the page he wanted to open.
export function roleGuard(...roles: string[]): CanActivateFn {
  return (_route, state) => {
    const auth = inject(AuthService);
    const router = inject(Router);
    if (auth.isLoggedIn() && auth.isExpired()) {
      auth.clearSession();
      auth.sessionExpired.set(true);
    }
    if (!auth.isLoggedIn()) {
      const queryParams: Record<string, string | number> = { returnUrl: state.url };
      if (auth.sessionExpired()) {
        queryParams['expired'] = 1;
      }
      return router.createUrlTree(['/login'], { queryParams });
    }
    if (!roles.includes(auth.role() ?? '')) {
      return router.createUrlTree(['/']);
    }
    return true;
  };
}