import { Component, inject } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { TranslatePipe } from '../../i18n/translate.pipe';

// Week 14 - Amina: a page for addresses that do not exist (route '**'),
// instead of silently jumping to the home page. Texts are translated (Week 14 - Gulsezim's i18n).
@Component({
  selector: 'app-not-found',
  standalone: true,
  imports: [RouterLink, TranslatePipe],
  template: `
    <main class="ui-page not-found">
      <p class="code">404</p>
      <h1>{{ 'Page not found' | translate }}</h1>
      <p class="ui-subtitle">
        {{ 'The address' | translate }} <code>{{ url }}</code> {{ 'does not exist on this site. Maybe the link is old or has a typo.' | translate }}
      </p>
      <div class="actions">
        <a class="ui-btn ui-btn-primary" routerLink="/">{{ 'Go to the doctors list' | translate }}</a>
        <a class="ui-btn ui-btn-soft" routerLink="/free-slots">{{ 'Find a free slot' | translate }}</a>
      </div>
    </main>
  `,
  styles: [`
    .not-found { text-align: center; padding: 72px 0; }
    .code { margin: 0; color: #1976c9; font-size: 72px; font-weight: 700; line-height: 1; }
    h1 { margin: 12px 0 8px; }
    code { overflow-wrap: anywhere; }
    .actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 12px; margin-top: 24px; }
    .actions a { text-decoration: none; }
  `]
})
export class NotFound {
  url = inject(Router).url;
}
