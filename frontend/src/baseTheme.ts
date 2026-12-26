import type { MantineThemeOverride } from '@mantine/core'

const fontFamily = "'Inter Variable', system-ui, sans-serif"

/** The look shared by the staff app and the public booking page. */
export const baseTheme = {
  primaryShade: 7,
  fontFamily,
  headings: { fontFamily },
  defaultRadius: 'md',
} satisfies MantineThemeOverride
