import { Routes } from '@angular/router';
import { Home } from './pages/home/home';
import { FreeSlots } from './pages/free-slots/free-slots';
import { Login } from './pages/login/login';
import { Register } from './pages/register/register';
import { Me } from './pages/me/me';
import { roleGuard } from './services/AuthService';
import { Reports } from './pages/reports/reports';

// Week 14 - Rostislav: the admin panel is split into pages (tabs) inside one layout.
import { AdminLayout } from './pages/admin-layout/admin-layout';
import { AdminAppointments } from './pages/admin-appointments/admin-appointments';
import { AdminPatients } from './pages/admin-patients/admin-patients';
import { AdminDoctors } from './pages/admin-doctors/admin-doctors';
import { AdminLeave } from './pages/admin-leave/admin-leave';
import { AdminAudit } from './pages/admin-audit/admin-audit';

// Week 12 - Gulsezim
// Doctor Dashboard: only doctors can access their personal page.
import { DoctorDashboard } from './pages/doctor-dashboard/doctor-dashboard';

// Week 13 - Gulsezim
// Public doctor profile.
import { DoctorProfile } from './pages/doctor-profile/doctor-profile';

export const routes: Routes = [
  { path: '', component: Home, pathMatch: 'full' },

  { path: 'free-slots', component: FreeSlots, title: 'Free Slots' },

  // Week 13 - Gulsezim
  // Patients and visitors can view doctor information.
  {
    path: 'doctors/:id',
    component: DoctorProfile,
    title: 'Doctor Profile'
  },

  { path: 'login', component: Login, title: 'Log in' },

  { path: 'register', component: Register, title: 'Register' },

  {
    path: 'me',
    component: Me,
    title: 'My Account',
    canActivate: [roleGuard('patient', 'doctor', 'admin', 'manager')]
  },

  // Week 14 - Rostislav: admin panel. roleGuard on the parent protects every tab.
  {
    path: 'admin',
    component: AdminLayout,
    canActivate: [roleGuard('admin')],
    children: [
      { path: '', redirectTo: 'appointments', pathMatch: 'full' },
      { path: 'appointments', component: AdminAppointments, title: 'Admin - Appointments' },
      { path: 'patients', component: AdminPatients, title: 'Admin - Patients' },
      { path: 'doctors', component: AdminDoctors, title: 'Admin - Doctors' },
      { path: 'leave', component: AdminLeave, title: 'Admin - Leave requests' },
      // Week 13 - Amina: change history of appointments (audit log)
      { path: 'audit', component: AdminAudit, title: 'Admin - History' }
    ]
  },

  {
    path: 'reports',
    component: Reports,
    title: 'Reports',
    canActivate: [roleGuard('admin', 'manager')]
  },

  // Week 12 - Gulsezim
  // Doctor can view today's patients and manage leave requests.
  {
    path: 'doctor/dashboard',
    component: DoctorDashboard,
    title: 'Doctor Dashboard',
    canActivate: [roleGuard('doctor')]
  },

  { path: '**', redirectTo: '' }
];