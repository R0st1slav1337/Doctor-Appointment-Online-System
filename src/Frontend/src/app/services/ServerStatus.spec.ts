import { HttpClient, HttpErrorResponse, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { environment } from '../../environments/environment';
import { errorText } from './http-errors';
import { ServerStatus, serverWakeUpInterceptor } from './ServerStatus';

// Week 14 - Amina: the API sleeps on Render; GET is repeated, POST is not, the banner is shown meanwhile.
describe('serverWakeUpInterceptor', () => {
  let http: HttpClient;
  let backend: HttpTestingController;
  let status: ServerStatus;
  const url = `${environment.apiUrl}/doctors/`;

  beforeEach(() => {
    vi.useFakeTimers();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(withInterceptors([serverWakeUpInterceptor])), provideHttpClientTesting()]
    });
    http = TestBed.inject(HttpClient);
    backend = TestBed.inject(HttpTestingController);
    status = TestBed.inject(ServerStatus);
  });

  afterEach(() => {
    backend.verify();
    vi.useRealTimers();
  });

  it('repeats a GET while the server answers 503 and hides the banner after success', () => {
    let result: unknown = null;
    http.get(url).subscribe((r) => (result = r));

    backend.expectOne(url).flush('', { status: 503, statusText: 'Service Unavailable' });
    expect(status.waking()).toBe(true);

    vi.advanceTimersByTime(5000);
    backend.expectOne(url).flush([{ doctor_id: 1 }]);
    expect(result).toEqual([{ doctor_id: 1 }]);
    expect(status.waking()).toBe(false);
  });

  it('shows the banner for a slow request', () => {
    http.get(url).subscribe();
    const req = backend.expectOne(url);
    vi.advanceTimersByTime(4100);
    expect(status.waking()).toBe(true);
    req.flush([]);
    expect(status.waking()).toBe(false);
  });

  it('does not repeat a POST (it could book twice)', () => {
    let error: HttpErrorResponse | null = null;
    http.post(`${environment.apiUrl}/appointments/`, {}).subscribe({ error: (e) => (error = e) });
    backend.expectOne(`${environment.apiUrl}/appointments/`).flush('', { status: 503, statusText: 'x' });
    vi.advanceTimersByTime(10000);
    backend.expectNone(`${environment.apiUrl}/appointments/`);
    expect(error!.status).toBe(503);
    expect(errorText(error, 'x')).toContain('waking up');
  });

  it('does not repeat a normal error like 400', () => {
    let error: HttpErrorResponse | null = null;
    http.get(url).subscribe({ error: (e) => (error = e) });
    backend.expectOne(url).flush({ detail: 'Bad input.' }, { status: 400, statusText: 'Bad Request' });
    vi.advanceTimersByTime(10000);
    backend.expectNone(url);
    expect(errorText(error, 'fallback')).toBe('Bad input.');
  });
});

describe('errorText', () => {
  const err = (status: number, body: unknown) => new HttpErrorResponse({ status, error: body });

  it('uses the detail from the API', () => {
    expect(errorText(err(409, { detail: 'Slot taken.' }), 'x')).toBe('Slot taken.');
  });
  it('joins DRF field errors', () => {
    expect(errorText(err(400, { phone: ['Too short.'] }), 'x')).toBe('Too short.');
  });
  it('does not show an HTML error page', () => {
    expect(errorText(err(500, '<html>Server Error</html>'), 'x')).toContain('Something went wrong on the server');
  });
  it('explains "no connection" as the server waking up', () => {
    expect(errorText(err(0, null), 'x')).toContain('waking up');
  });
});
