# ER diagram

12 tables of the clinic database with primary keys (PK), foreign keys (FK) and unique keys (UK).
Full definition: [database/01_schema.sql](../database/01_schema.sql). Login accounts and password hashes are in the
Django table `auth_user` (linked to patients and doctors by email), not in the clinic tables.

![ER diagram](er_diagram.png)

```mermaid
erDiagram
    specialties ||--o{ doctors : "has"
    phone_countries ||--o{ patients : "phone country"
    doctors ||--o{ time_slots : "has"
    doctors ||--o{ weekly_schedules : "works by"
    doctors ||--o{ doctor_unavailability : "is away"
    doctors ||--o{ doctor_leave_requests : "requests"
    patients ||--o{ appointments : "books"
    time_slots ||--o{ appointments : "is booked in"
    appointments ||--o{ appointment_audit : "history"
    patients ||--o{ notifications : "receives"
    appointments ||--o{ notifications : "about"
    appointments ||--o| doctor_reviews : "rated by"
    patients ||--o{ doctor_reviews : "writes"
    doctors ||--o{ doctor_reviews : "gets"

    specialties { int specialty_id PK
        varchar name UK
        boolean is_active }
    doctors { int doctor_id PK
        int specialty_id FK
        varchar full_name
        citext email UK
        int consultation_fee_kzt
        boolean is_active
        smallint experience_years }
    phone_countries { char country_code PK
        varchar dial_code
        smallint min_digits
        smallint max_digits }
    patients { int patient_id PK
        varchar full_name
        citext email UK
        char phone_country FK
        varchar phone UK
        date birth_date }
    time_slots { int slot_id PK
        int doctor_id FK
        date slot_date
        time start_time
        time end_time }
    weekly_schedules { int schedule_id PK
        int doctor_id FK
        int day_of_week
        time start_time
        time end_time
        time lunch_start
        time lunch_end }
    doctor_unavailability { int unavailability_id PK
        int doctor_id FK
        date start_date
        date end_date
        varchar reason }
    doctor_leave_requests { int request_id PK
        int doctor_id FK
        date start_date
        date end_date
        varchar status }
    appointments { int appointment_id PK
        int patient_id FK
        int slot_id FK
        varchar status
        text reason
        varchar rebooking_status }
    appointment_audit { bigint audit_id PK
        int appointment_id FK
        varchar action
        varchar old_status
        varchar new_status
        varchar changed_by
        timestamptz changed_at }
    notifications { int notification_id PK
        int patient_id FK
        int appointment_id FK
        varchar kind
        timestamptz read_at }
    doctor_reviews { int review_id PK
        int appointment_id FK
        int patient_id FK
        int doctor_id FK
        smallint rating
        varchar comment }
```
