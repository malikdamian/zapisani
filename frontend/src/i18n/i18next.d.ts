import 'i18next'

import type pl from './locales/pl.json'

// Type-checks translation keys: t('login.title') compiles, t('login.titel') does not.
declare module 'i18next' {
  interface CustomTypeOptions {
    resources: { translation: typeof pl }
  }
}
