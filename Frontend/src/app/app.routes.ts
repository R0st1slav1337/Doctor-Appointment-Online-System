import { Routes } from '@angular/router';
import { Home } from './pages/home/home';
import { roleGuard } from './services/AuthService';

// Week 14 - Rostislav: lazy loading. Only the home page is in the first download (main bundle);
// every other page is downloaded the first time somebody opens it (loadComponent).
// A visitor never downloads the admin panel or the doctor dashboard, and the first page opens faster.

export const routes: Routes = [
  { path: '', component: Home, pathMatch: 'full' },

  {
    path: 'free-slots',
    loadComponent: () => import('./pages/free-slots/free-slots').then(m => m.FreeSlots),
    title: 'Free Slots'
  },

  // Week 13 - Gulsezim
  // Patients and visitors can view doctor information.
  {
    path: 'doctors/:id',
    loadComponent: () => import('./pages/doctor-profile/doctor-profile').then(m => m.DoctorProfile),
    title: 'Doctor Profile'
  },

  { path: 'login', loadComponent: () => import('./pages/login/login').then(m => m.Login), title: 'Log in' },

  {
    path: 'register',
    loadComponent: () => import('./pages/register/register').then(m => m.Register),
    title: 'Register'
  },

  {
    path: 'me',
    loadComponent: () => import('./pages/me/me').then(m => m.Me),
    title: 'My Account',
    canActivate: [roleGuard('patient', 'doctor', 'admin', 'manager')]
  },

  // Week 14 - Rostislav: admin panel. roleGuard on the parent protects every tab.
  {
    path: 'admin',
    loadComponent: () => import('./pages/admin-layout/admin-layout').then(m => m.AdminLayout),
    canActivate: [roleGuard('admin')],
    children: [
      { path: '', redirectTo: 'appointments', pathMatch: 'full' },
      {
        path: 'appointments',
        loadComponent: () => import('./pages/admin-appointments/admin-appointments').then(m => m.AdminAppointments),
        title: 'Admin - Appointments'
      },
      {
        path: 'patients',
        loadComponent: () => import('./pages/admin-patients/admin-patients').then(m => m.AdminPatients),
        title: 'Admin - Patients'
      },
      {
        path: 'doctors',
        loadComponent: () => import('./pages/admin-doctors/admin-doctors').then(m => m.AdminDoctors),
        title: 'Admin - Doctors'
      },
      {
        path: 'leave',
        loadComponent: () => import('./pages/admin-leave/admin-leave').then(m => m.AdminLeave),
        title: 'Admin - Leave requests'
      },
      // Week 13 - Amina: change history of appointments (audit log)
      {
        path: 'audit',
        loadComponent: () => import('./pages/admin-audit/admin-audit').then(m => m.AdminAudit),
        title: 'Admin - History'
      }
    ]
  },

  {
    path: 'reports',
    loadComponent: () => import('./pages/reports/reports').then(m => m.Reports),
    title: 'Reports',
    canActivate: [roleGuard('admin', 'manager')]
  },

  // Week 12 - Gulsezim
  // Doctor can view today's patients and manage leave requests.
  {
    path: 'doctor/dashboard',
    loadComponent: () => import('./pages/doctor-dashboard/doctor-dashboard').then(m => m.DoctorDashboard),
    title: 'Doctor Dashboard',
    canActivate: [roleGuard('doctor')]
  },

  // Week 14 - Amina: unknown address -> "Page not found" instead of a silent jump to the home page
  {
    path: '**',
    loadComponent: () => import('./pages/not-found/not-found').then(m => m.NotFound),
    title: 'Page not found'
  }
];
