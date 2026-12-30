import React, { useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import type { AppLanguage } from '../i18n';
import { Button } from '../components/ui';

export type { AppLanguage };

/**
 * Thin compatibility wrapper around react-i18next so existing consumers of
 * `useLanguage()` and `<LanguageToggle />` stay seamlessly synced with i18next.
 */
export function LanguageProvider({
  children,
}: {
  children: React.ReactNode;
}): React.ReactElement {
  return <>{children}</>;
}

export function useLanguage() {
  const { t, i18n } = useTranslation();
  const lang: AppLanguage = i18n.language === 'ne' ? 'ne' : 'en';

  const setLang = useCallback(
    (next: AppLanguage) => {
      void i18n.changeLanguage(next);
    },
    [i18n]
  );

  const toggleLang = useCallback(() => {
    void i18n.changeLanguage(lang === 'en' ? 'ne' : 'en');
  }, [i18n, lang]);

  return { lang, setLang, toggleLang, t };
}

export function LanguageToggle(): React.ReactElement {
  const { lang, toggleLang } = useLanguage();
  return (
    <Button
      variant="secondary"
      size="sm"
      onClick={toggleLang}
      aria-label={lang === 'en' ? 'Switch language to Nepali' : 'Switch language to English'}
      title={lang === 'en' ? 'नेपालीमा हेर्नुहोस्' : 'View in English'}
    >
      {lang === 'en' ? 'नेपाली' : 'English'}
    </Button>
  );
}
