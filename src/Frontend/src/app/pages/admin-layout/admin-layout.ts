import { TranslatePipe } from '../../i18n/translate.pipe';
import { Component } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

// Week 14 - Rostislav: the admin panel is split into several pages.
// This layout shows the common header and the tabs; the chosen page is shown in <router-outlet>.
// Every child route is protected by roleGuard('admin') on the parent route (app.routes.ts).
@Component({
  selector: 'app-admin-layout',
  standalone: true,
  imports: [TranslatePipe, RouterOutlet, RouterLink, RouterLinkActive],
  templateUrl: './admin-layout.html',
  styleUrl: './admin-layout.css'
})
export class AdminLayout {
  tabs = [
    { path: 'appointments', label: 'Appointments' },
    { path: 'patients', label: 'Patients' },
    { path: 'doctors', label: 'Doctors' },
    { path: 'leave', label: 'Leave requests' },
    { path: 'audit', label: 'History' }
  ];
}
