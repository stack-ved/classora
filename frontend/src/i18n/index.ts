import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import en from './locales/en.json';
import ne from './locales/ne.json';

export const LANG_STORAGE_KEY = 'classora_lang';
export type AppLanguage = 'en' | 'ne';

function detectInitialLanguage(): AppLanguage {
  try {
    const stored = localStorage.getItem(LANG_STORAGE_KEY);
    if (stored === 'en' || stored === 'ne') {
      return stored;
    }
  } catch {
    // localStorage unavailable
  }
  return 'en';
}

const initialLng = detectInitialLanguage();

void i18n.use(initReactI18next).init({
  resources: {
    en: { translation: en },
    ne: { translation: ne },
  },
  lng: initialLng,
  fallbackLng: 'en',
  interpolation: {
    escapeValue: false,
  },
});

if (typeof document !== 'undefined') {
  document.documentElement.lang = initialLng;
}

i18n.on('languageChanged', (lng) => {
  const normalized: AppLanguage = lng === 'ne' ? 'ne' : 'en';
  if (typeof document !== 'undefined') {
    document.documentElement.lang = normalized;
  }
  try {
    localStorage.setItem(LANG_STORAGE_KEY, normalized);
  } catch {
    // Ignore storage errors
  }
});

export default i18n;
