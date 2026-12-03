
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

  translate(key: string): string {
    return TRANSLATIONS[this.language()][key]
      ?? EN[key]
      ?? key;
  }
}
