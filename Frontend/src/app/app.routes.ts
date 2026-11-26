import { Routes } from '@angular/router';
import { Home } from './pages/home/home';
import { FreeSlots } from './pages/free-slots/free-slots';
import { Login } from './pages/login/login';
import { Register } from './pages/register/register';
import { Me } from './pages/me/me';
import { roleGuard } from './services/AuthService';
import { AdminDoctors } from './pages/admin-doctors/admin-doctors';
import { Reports } from './pages/reports/reports';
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

  {
    path: 'admin/doctors',
    component: AdminDoctors,
    title: 'Manage Doctors',
    canActivate: [roleGuard('admin')]
  },
  // Week 13 - Amina: change history of appointments (audit log)
  {
    path: 'admin/audit',
    component: AdminAudit,
    title: 'Change history',
    canActivate: [roleGuard('admin')]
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