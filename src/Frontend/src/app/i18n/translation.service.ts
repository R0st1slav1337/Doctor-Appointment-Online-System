
import { Injectable, signal } from '@angular/core';
import { EN } from './en';
import { RU } from './ru';
import { KK } from './kk';

export type Language = 'en' | 'ru' | 'kk';

const TRANSLATIONS: Record<Language, Record<string, string>> = {
  en: EN,
  ru: RU,
  kk: KK
};

@Injectable({
  providedIn: 'root'
})
export class TranslationService {

  private readonly storageKey = 'cliniccare-language';

  private readonly currentLanguage = signal<Language>(
    this.getSavedLanguage()
  );

  readonly language = this.currentLanguage.asReadonly();

  constructor() {
    document.documentElement.lang = this.language();
  }

  private getSavedLanguage(): Language {
    const saved = localStorage.getItem(this.storageKey);

    if (saved === 'en' || saved === 'ru' || saved === 'kk') {
      return saved;
    }

    return 'en';
  }

  setLanguage(language: Language): void {
    this.currentLanguage.set(language);
    localStorage.setItem(this.storageKey, language);
    document.documentElement.lang = language;
  }

  // Week 14 - Rostislav: a date written with words (weekday, month) in the chosen language,
  // e.g. "Friday, 4 December" / "пятница, 4 декабря" / "жұма, 4 желтоқсан".
  // A plain 'YYYY-MM-DD' string is read as a local date, so the day never shifts.
  formatDate(value: string | Date, options: Intl.DateTimeFormatOptions): string {
    const locales: Record<Language, string> = { en: 'en-GB', ru: 'ru-RU', kk: 'kk-KZ' };
    const date = typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)
      ? new Date(`${value}T00:00:00`)
      : new Date(value);
    return date.toLocaleDateString(locales[this.language()], options);
  }

  translate(key: string): string {
    return TRANSLATIONS[this.language()][key]
      ?? EN[key]
      ?? key;
  }
}
