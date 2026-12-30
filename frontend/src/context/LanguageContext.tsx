import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { Button } from '../components/ui';

export type AppLanguage = 'en' | 'ne';

const LANG_STORAGE_KEY = 'classora_lang';

const TRANSLATIONS: Record<AppLanguage, Record<string, string>> = {
  en: {
    'nav.dailyDesk': 'Daily Desk',
    'nav.myClasses': 'My Classes',
    'nav.assignments': 'Assignments',
    'nav.createAssignment': 'Create Assignment',
    'nav.practicals': 'Practical Marks',
    'nav.reviewQueue': 'Waiting for Review',
    'nav.publishedFeedback': 'Published Feedback',
    'nav.studentDiscussions': 'Student Discussions',
    'nav.myLearning': 'Dashboard',
    'nav.myAssignments': 'My Assignments',
    'nav.submittedWork': 'Submitted Work',
    'nav.teacherFeedback': 'View Feedback',
    'nav.studentProgress': 'Student Progress',
    'nav.joinClass': 'Join a Class',
    'nav.guardianDashboard': 'Guardian Portal',
    'nav.adminOverview': 'Admin Overview',
    'common.signIn': 'Sign In',
    'common.signOut': 'Sign Out',
    'common.pending': 'Pending',
    'common.completed': 'Completed',
    'common.verified': 'Verified',
    'common.rejected': 'Rejected',
    'common.suspended': 'Suspended',
    'common.guardian': 'Parent / Guardian',
    'common.student': 'Student',
    'common.teacher': 'Teacher',
    'common.admin': 'Administrator',
    'guardian.title': 'Guardian Portal',
    'guardian.subtitle': "Monitor your child's attendance, assignments, and teacher-approved feedback.",
    'guardian.requestLink': 'Request Student Link',
    'guardian.pendingNotice': 'Your guardian link is pending school administrator approval. Only verified guardians can view student records.',
    'discussions.title': 'Student Discussions',
    'discussions.subtitle': 'Ask academic questions, share explanations, and discuss assignments safely.',
    'discussions.newPost': 'New Discussion',
    'discussions.searchPlaceholder': 'Search discussions by title or question...',
    'discussions.replyPlaceholder': 'Write a helpful reply or explanation...',
    'discussions.helpful': 'Helpful',
    'discussions.report': 'Report',
  },
  ne: {
    'nav.dailyDesk': 'मुख्य पृष्ठ',
    'nav.myClasses': 'मेरा कक्षाहरू',
    'nav.assignments': 'गृहकार्यहरू',
    'nav.createAssignment': 'नयाँ गृहकार्य बनाउनुहोस्',
    'nav.practicals': 'प्रयोगात्मक अंक',
    'nav.reviewQueue': 'जाँचको पर्खाइमा',
    'nav.publishedFeedback': 'प्रकाशित प्रतिक्रिया',
    'nav.studentDiscussions': 'विद्यार्थी छलफल',
    'nav.myLearning': 'मुख्य पृष्ठ',
    'nav.myAssignments': 'मेरा गृहकार्य',
    'nav.submittedWork': 'बुझाइएको काम',
    'nav.teacherFeedback': 'प्रतिक्रिया हेर्नुहोस्',
    'nav.studentProgress': 'विद्यार्थीको प्रगति',
    'nav.joinClass': 'कक्षामा सामेल हुनुहोस्',
    'nav.guardianDashboard': 'अभिभावक पोर्टल',
    'nav.adminOverview': 'प्रशासन मुख्य पृष्ठ',
    'common.signIn': 'साइन इन',
    'common.signOut': 'साइन आउट',
    'common.pending': 'बाँकी',
    'common.completed': 'पूरा भयो',
    'common.verified': 'प्रमाणित',
    'common.rejected': 'अस्वीकृत',
    'common.suspended': 'निलम्बित',
    'common.guardian': 'अभिभावक',
    'common.student': 'विद्यार्थी',
    'common.teacher': 'शिक्षक',
    'common.admin': 'प्रशासक',
    'guardian.title': 'अभिभावक पोर्टल',
    'guardian.subtitle': 'तपाईंको नानीको हाजिरी, गृहकार्य र शिक्षकले स्वीकृत गरेको प्रतिक्रिया हेर्नुहोस्।',
    'guardian.requestLink': 'विद्यार्थी जोड्न अनुरोध गर्नुहोस्',
    'guardian.pendingNotice': 'तपाईंको अभिभावक प्रमाणीकरण विद्यालय प्रशासकको स्वीकृतिको पर्खाइमा छ। प्रमाणित अभिभावकले मात्र विद्यार्थीको विवरण हेर्न सक्नुहुन्छ।',
    'discussions.title': 'विद्यार्थी छलफल मञ्च',
    'discussions.subtitle': 'शैक्षिक प्रश्न सोध्नुहोस्, उत्तर साझा गर्नुहोस् र गृहकार्यबारे छलफल गर्नुहोस्।',
    'discussions.newPost': 'नयाँ छलफल सुरु गर्नुहोस्',
    'discussions.searchPlaceholder': 'शीर्षक वा प्रश्न खोज्नुहोस्...',
    'discussions.replyPlaceholder': 'उपयोगी उत्तर वा व्याख्या लेख्नुहोस्...',
    'discussions.helpful': 'उपयोगी',
    'discussions.report': 'रिपोर्ट गर्नुहोस्',
  },
};

interface LanguageContextValue {
  lang: AppLanguage;
  setLang: (next: AppLanguage) => void;
  toggleLang: () => void;
  t: (key: string, fallback?: string) => string;
}

const LanguageContext = createContext<LanguageContextValue | null>(null);

function getInitialLang(): AppLanguage {
  try {
    const stored = localStorage.getItem(LANG_STORAGE_KEY);
    if (stored === 'en' || stored === 'ne') return stored;
  } catch {
    // Ignore storage errors
  }
  return 'en';
}

export function LanguageProvider({
  children,
}: {
  children: React.ReactNode;
}): React.ReactElement {
  const [lang, setLangState] = useState<AppLanguage>(getInitialLang);

  useEffect(() => {
    document.documentElement.lang = lang;
    try {
      localStorage.setItem(LANG_STORAGE_KEY, lang);
    } catch {
      // Ignore storage errors
    }
  }, [lang]);

  const setLang = useCallback((next: AppLanguage) => {
    setLangState(next);
  }, []);

  const toggleLang = useCallback(() => {
    setLangState((prev) => (prev === 'en' ? 'ne' : 'en'));
  }, []);

  const t = useCallback(
    (key: string, fallback?: string) => {
      return TRANSLATIONS[lang][key] ?? TRANSLATIONS.en[key] ?? fallback ?? key;
    },
    [lang]
  );

  const value = useMemo(
    () => ({ lang, setLang, toggleLang, t }),
    [lang, setLang, toggleLang, t]
  );

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useLanguage(): LanguageContextValue {
  const ctx = useContext(LanguageContext);
  if (!ctx) {
    throw new Error('useLanguage must be used within LanguageProvider');
  }
  return ctx;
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
