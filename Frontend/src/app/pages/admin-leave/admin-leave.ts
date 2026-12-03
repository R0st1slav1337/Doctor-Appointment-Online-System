import { TranslatePipe } from '../../i18n/translate.pipe';
import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { environment } from '../../../environments/environment';
import { errorText } from '../../services/http-errors';

const API = environment.apiUrl;

// Week 12 - Gulsezim
// Doctor leave requests displayed on the administrator page.
interface DoctorLeaveRequest {
  request_id: number;
  doctor_id: number;
  doctor_name: string;
  start_date: string;
  end_date: string;
  reason: string;
  status: string;
  created_at: string;
}

// Week 14 - Rostislav: "Leave requests" page of the admin panel
// (Gulsezim's code, moved from the old single admin page without changes).
@Component({
  selector: 'app-admin-leave',
  standalone: true,
  imports: [TranslatePipe, DatePipe],
  templateUrl: './admin-leave.html',
  styleUrl: './admin-leave.css'
})
export class AdminLeave implements OnInit {
  private http = inject(HttpClient);

  leaveRequests = signal<DoctorLeaveRequest[]>([]);
  leaveLoading = signal(false);
  reviewingLeaveId = signal<number | null>(null);
  errorMessage = signal('');
  successMessage = signal('');

  ngOnInit(): void {
    this.loadLeaveRequests();
  }

  // "sick_leave" -> "sick leave" (the CSS makes the first letter capital)
  humanize(value: string): string {
    return value.replace(/_/g, ' ');
  }

  // Week 12 - Gulsezim
  // Load all vacation, sick leave and day-off requests.
  loadLeaveRequests() {
    this.leaveLoading.set(true);

    this.http.get<DoctorLeaveRequest[]>(
      `${API}/admin/leave/`
    ).subscribe({
      next: (list) => {
        this.leaveRequests.set(list);
        this.leaveLoading.set(false);
      },
      error: (err) => {
        this.leaveLoading.set(false);
        this.errorMessage.set(
          errorText(err, 'Failed to load leave requests.')
        );
      }
    });
  }

  // Week 12 - Gulsezim
  // Approve or reject the doctor's absence request.
  // Only the backend can make the final decision.
  reviewLeave(
    requestId: number,
    decision: 'approved' | 'rejected'
  ) {
    const action = decision === 'approved' ? 'approve' : 'reject';

    if (!window.confirm(`Do you want to ${action} this leave request?`)) {
      return;
    }

    this.errorMessage.set('');
    this.successMessage.set('');
    this.reviewingLeaveId.set(requestId);

    this.http.post(`${API}/admin/leave/review/`, {
      request_id: requestId,
      decision
    }).subscribe({
      next: () => {
        this.reviewingLeaveId.set(null);

        this.successMessage.set(
          `Leave request ${decision} successfully.`
        );

        this.loadLeaveRequests();
      },
      error: (err) => {
        this.reviewingLeaveId.set(null);

        this.errorMessage.set(
          errorText(err, 'Failed to review leave request.')
        );
      }
    });
  }
}
