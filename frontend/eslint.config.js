import js from '@eslint/js'
import prettier from 'eslint-config-prettier'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import { defineConfig, globalIgnores } from 'eslint/config'
import globals from 'globals'
import tseslint from 'typescript-eslint'

export default defineConfig([
  globalIgnores(['dist', 'dist-booking']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommended,
      reactHooks.configs.flat['recommended-latest'],
      reactRefresh.configs.vite,
    ],
    languageOptions: {
      globals: globals.browser,
    },
  },
  {
    files: ['booking/**/*.{ts,tsx}'],
    rules: {
      // The public page must not carry the staff app (ADR 016).
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              regex: '/src/(?!lib/format$|lib/errorReports$|api/http$|baseTheme$|touch\\.css$)',
              message: 'Only shared files without staff code can be used in booking/.',
            },
          ],
        },
      ],
    },
  },
  prettier,
])
