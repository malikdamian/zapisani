import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'

import pl from './locales/pl.json'

// Polish is the only language for now. A new language is a new file in ./locales.
export const resources = { pl: { translation: pl } } as const

void i18n.use(initReactI18next).init({
  resources,
  lng: 'pl',
  fallbackLng: 'pl',
  interpolation: { escapeValue: false }, // React escapes values already.
})

export default i18n
