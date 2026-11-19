import { ApplicationConfig, provideBrowserGlobalErrorListeners } from '@angular/core';
import { provideRouter, TitleStrategy } from '@angular/router';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { PageTitle } from './services/page-title';

import { routes } from './app.routes';
import { authInterceptor } from './services/AuthService';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideRouter(routes),
    { provide: TitleStrategy, useClass: PageTitle },
    provideHttpClient(withInterceptors([authInterceptor])),
  ]
};