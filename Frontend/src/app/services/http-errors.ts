import { HttpErrorResponse } from '@angular/common/http';

// Week 14 - Amina: one place that turns a failed request into a text for the user.
// Every page calls errorText(err, 'what failed') instead of showing "Failed to connect" or an empty message.

export const WAKING_UP_TEXT = 'Server is waking up, please wait...';

/** No answer at all (0) or a gateway error: on Render's free plan this means the API is still starting. */
export function isServerWaking(err: unknown): boolean {
  return err instanceof HttpErrorResponse && [0, 502, 503, 504].includes(err.status);
}

export function errorText(err: unknown, fallback: string): string {
  if (!(err instanceof HttpErrorResponse)) {
    return fallback;
  }
  if (isServerWaking(err)) {
    return 'Server is waking up, please wait a few seconds and try again.';
  }
  // our API always answers {"detail": "..."}; DRF validation errors look like {"field": ["text"]}
  const body = err.error;
  if (body && typeof body === 'object') {
    if (typeof body.detail === 'string' && body.detail.trim()) {
      return body.detail;
    }
    const messages = Object.values(body).flat().filter((m): m is string => typeof m === 'string');
    if (messages.length) {
      return messages.join(' ');
    }
  }
  switch (err.status) {
    case 401: return 'Please log in again.';
    case 403: return 'This action is not allowed for your role.';
    case 404: return `${fallback} It was not found - maybe it was already changed or removed.`;
    case 429: return 'Too many attempts. Please wait a minute and try again.';
  }
  if (err.status >= 500) {
    return 'Something went wrong on the server. Please try again in a minute.';
  }
  return fallback;
}
