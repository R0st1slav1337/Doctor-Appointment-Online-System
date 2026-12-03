import { HttpInterceptorFn } from '@angular/common/http';
import { computed, inject, Injectable, signal } from '@angular/core';
import { finalize, retry, throwError, timer } from 'rxjs';
import { environment } from '../../environments/environment';
import { isServerWaking } from './http-errors';

const API = environment.apiUrl;
const SLOW_MS = 4000;      // a request slower than this: show "Server is waking up"
const RETRY_MS = 5000;     // wait between retries of a GET while the server starts
const MAX_RETRIES = 12;    // 12 x 5 s = one minute, Render needs up to a minute to wake up

// Week 14 - Amina: Render's free plan puts the API to sleep after 15 minutes without requests.
// The first request then hangs or fails for up to a minute. Instead of "Failed to connect" the site shows
// a banner "Server is waking up, please wait..." and quietly repeats GET requests until the server answers.
@Injectable({ providedIn: 'root' })
export class ServerStatus {
  private slowRequests = signal(0);
  waking = computed(() => this.slowRequests() > 0);

  add() {
    this.slowRequests.update((n) => n + 1);
  }

  remove() {
    this.slowRequests.update((n) => Math.max(n - 1, 0));
  }
}

export const serverWakeUpInterceptor: HttpInterceptorFn = (req, next) => {
  if (!req.url.startsWith(API)) {
    return next(req);
  }
  const status = inject(ServerStatus);
  let counted = false;
  const markSlow = () => {
    if (!counted) {
      counted = true;
      status.add();
    }
  };
  const slowTimer = setTimeout(markSlow, SLOW_MS);
  // only GET is repeated: repeating a POST could book or cancel twice
  const retries = req.method === 'GET' ? MAX_RETRIES : 0;

  return next(req).pipe(
    retry({
      count: retries,
      delay: (err) => {
        if (!isServerWaking(err)) {
          return throwError(() => err);
        }
        markSlow();
        return timer(RETRY_MS);
      }
    }),
    finalize(() => {
      clearTimeout(slowTimer);
      if (counted) {
        status.remove();
      }
    })
  );
};
