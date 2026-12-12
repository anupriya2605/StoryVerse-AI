import React, { createContext, useContext, useEffect, useState } from "react";
import {
  LanguageCode,
  TRANSLATIONS,
  TranslationKey,
  translateFeedbackTag,
  translateGenre,
  translateGenreDescription,
  translateRecommendationReason,
} from "../i18n/translations";

interface LanguageContextValue {
  language: LanguageCode;
  setLanguage: (lang: LanguageCode) => void;
  t: (key: TranslationKey) => string;
  tg: (genre: string) => string;
  tgd: (genre: string, fallback?: string) => string;
  tfTag: (tag: string) => string;
  tReason: (reason: string) => string;
}

const LanguageContext = createContext<LanguageContextValue | null>(null);
const LANG_STORAGE_KEY = "storyverse_ui_lang";

export function LanguageProvider({ children }: { children: React.ReactNode }) {
  const [language, setLanguageState] = useState<LanguageCode>(() => {
    const saved = localStorage.getItem(LANG_STORAGE_KEY) as LanguageCode | null;
    return saved && saved in TRANSLATIONS ? saved : "en";
  });

  useEffect(() => {
    document.documentElement.lang = language;
    localStorage.setItem(LANG_STORAGE_KEY, language);
  }, [language]);

  const setLanguage = (lang: LanguageCode) => {
    setLanguageState(lang);
  };

  const t = (key: TranslationKey): string => {
    return TRANSLATIONS[language]?.[key] || TRANSLATIONS.en[key] || key;
  };

  const tg = (genre: string): string => translateGenre(genre, language);
  const tgd = (genre: string, fallback = ""): string => translateGenreDescription(genre, language, fallback);
  const tfTag = (tag: string): string => translateFeedbackTag(tag, language);
  const tReason = (reason: string): string => translateRecommendationReason(reason, language);

  return (
    <LanguageContext.Provider value={{ language, setLanguage, t, tg, tgd, tfTag, tReason }}>
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  const ctx = useContext(LanguageContext);
  if (!ctx) throw new Error("useLanguage must be used within LanguageProvider");
  return ctx;
}
