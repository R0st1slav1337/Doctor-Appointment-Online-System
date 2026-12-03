import { ApplicationConfig, provideBrowserGlobalErrorListeners } from '@angular/core';
import { provideRouter, TitleStrategy, withInMemoryScrolling } from '@angular/router';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { PageTitle } from './services/page-title';

import { routes } from './app.routes';
import { authInterceptor } from './services/AuthService';
import { serverWakeUpInterceptor } from './services/ServerStatus';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideRouter(routes, withInMemoryScrolling({ anchorScrolling: 'enabled' })),
    { provide: TitleStrategy, useClass: PageTitle },
    // Week 14 - Amina: serverWakeUpInterceptor repeats requests while the Render server wakes up
    provideHttpClient(withInterceptors([authInterceptor, serverWakeUpInterceptor])),
  ]
};