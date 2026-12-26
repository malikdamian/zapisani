import {
  createTheme,
  type CSSVariablesResolver,
  type MantineColorsTuple,
  type MantineThemeOverride,
} from '@mantine/core'

import { baseTheme } from '../src/baseTheme'

/** The colour while the salon is loading; the same as in the salon's settings. */
export const DEFAULT_COLOR = '#96475a'

function mix(hex: string, other: number, share: number): string {
  const channels = [1, 3, 5].map((start) => parseInt(hex.slice(start, start + 2), 16))
  const mixed = channels.map((value) => Math.round(value + (other - value) * share))
  return `#${mixed.map((value) => value.toString(16).padStart(2, '0')).join('')}`
}

/** Mantine's ten shades of the salon's colour. The colour itself is number 7, like the brand in
 * the staff app, so white text on it has the contrast the settings checked. */
export function shadesOf(color: string): MantineColorsTuple {
  const lighter = [0.88, 0.76, 0.62, 0.48, 0.34, 0.2, 0.1].map((share) => mix(color, 255, share))
  const darker = [0.15, 0.3].map((share) => mix(color, 0, share))
  return [...lighter, mix(color, 0, 0), ...darker] as unknown as MantineColorsTuple
}

export function salonTheme(color: string): MantineThemeOverride {
  return createTheme({
    ...baseTheme,
    primaryColor: 'salon',
    colors: { salon: shadesOf(color) },
    black: '#22201f',
  })
}

export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: { '--line': '#e6e0de', '--control-line': '#8f8683' },
  light: {
    '--mantine-color-error': '#b42318',
    '--mantine-color-dimmed': '#655e5c',
    '--mantine-color-placeholder': '#6f6865',
  },
  dark: {},
})
