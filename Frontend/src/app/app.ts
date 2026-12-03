
import { Component, inject } from '@angular/core';
import { Router, RouterLink, RouterOutlet } from '@angular/router';
import { NotificationService } from './services/NotificationService';
import { AuthService } from './services/AuthService';
import { TranslationService } from './i18n/translation.service';
import { TranslatePipe } from './i18n/translate.pipe';
import { ServerStatus } from './services/ServerStatus';
import { WAKING_UP_TEXT } from './services/http-errors';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, RouterLink, TranslatePipe],
  templateUrl: './app.html',
  styleUrl: './app.css'
})
export class App {
  auth = inject(AuthService);
  notifications = inject(NotificationService);
  translation = inject(TranslationService);
  server = inject(ServerStatus);
  wakingUpText = WAKING_UP_TEXT;
  private router = inject(Router);

  logout() {
    this.auth.logout();
    this.router.navigate(['/login']);
  }
}
