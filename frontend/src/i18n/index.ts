import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "./en";
import ru from "./ru";
import uz from "./uz";

export const LANGUAGES = ["ru", "en", "uz"] as const;
export type Language = (typeof LANGUAGES)[number];

void i18n.use(initReactI18next).init({
  resources: { ru: { translation: ru }, en: { translation: en }, uz: { translation: uz } },
  lng: "ru",
  fallbackLng: "en",
  interpolation: { escapeValue: false },
});

export function setLanguage(language: string): void {
  if ((LANGUAGES as readonly string[]).includes(language) && i18n.language !== language) {
    void i18n.changeLanguage(language);
    document.documentElement.lang = language;
  }
}

export default i18n;
