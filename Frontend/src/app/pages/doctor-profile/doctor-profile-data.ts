// Week 13 - Gulsezim
// Fictional professional information for demo doctor profiles.

export interface DoctorProfileInfo {
  experience: number;
  education: string;
  languages: string;
  biography: string;
}

export const DOCTOR_PROFILES: Record<string, DoctorProfileInfo> = {
  'Dr. Aigerim Nurtaeva': {
    experience: 12,
    education: 'Kazakh National Medical University',
    languages: 'Kazakh, Russian, English',
    biography: 'Specializes in general medicine, preventive healthcare and treatment of common diseases. Provides individual consultations and helps patients maintain a healthy lifestyle.'
  },
  'Dr. Marat Sadykov': {
    experience: 15,
    education: 'Astana Medical University',
    languages: 'Kazakh, Russian',
    biography: 'Experienced cardiologist specializing in heart diseases, blood pressure management and cardiovascular health.'
  },
  'Dr. Dana Omarova': {
    experience: 8,
    education: 'Kazakh National Medical University',
    languages: 'Kazakh, Russian, English',
    biography: 'Specializes in skin diseases, acne treatment and dermatological consultations. Provides individual skincare recommendations.'
  },
  'Dr. Arman Bekov': {
    experience: 10,
    education: 'Karaganda Medical University',
    languages: 'Kazakh, Russian',
    biography: 'Provides general medical consultations, health examinations and preventive care for adult patients.'
  },
  'Dr. Amina Tulegenova': {
    experience: 7,
    education: 'Astana Medical University',
    languages: 'Kazakh, Russian, English',
    biography: 'Focuses on general healthcare, disease prevention and individual treatment plans.'
  },
  'Dr. Dias Karimov': {
    experience: 11,
    education: 'Semey Medical University',
    languages: 'Kazakh, Russian',
    biography: 'Experienced in general medicine, diagnosis and treatment of common health conditions.'
  },
  'Dr. Madina Akhmetova': {
    experience: 13,
    education: 'Kazakh National Medical University',
    languages: 'Kazakh, Russian, English',
    biography: 'Specializes in cardiovascular diseases, heart health and preventive cardiology.'
  },
  'Dr. Alikhan Zhumabayev': {
    experience: 16,
    education: 'Karaganda Medical University',
    languages: 'Kazakh, Russian',
    biography: 'Provides cardiovascular consultations and treatment for chronic heart conditions.'
  },
  'Dr. Aisha Iskakova': {
    experience: 9,
    education: 'Astana Medical University',
    languages: 'Kazakh, Russian, English',
    biography: 'Focuses on heart disease prevention, cardiovascular examinations and individual patient care.'
  },
  'Dr. Kamila Nurgaliyeva': {
    experience: 8,
    education: 'Kazakh National Medical University',
    languages: 'Kazakh, Russian, English',
    biography: 'Specializes in dermatology, skin health and treatment of common skin conditions.'
  },
  'Dr. Timur Askarov': {
    experience: 14,
    education: 'Semey Medical University',
    languages: 'Kazakh, Russian',
    biography: 'Experienced dermatologist providing consultations and treatment for various skin diseases.'
  },
  'Dr. Sofia Kim': {
    experience: 10,
    education: 'Karaganda Medical University',
    languages: 'Russian, English, Korean',
    biography: 'Specializes in dermatological care, skin examinations and acne treatment.'
  }
};