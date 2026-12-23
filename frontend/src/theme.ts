import {
  Alert,
  createTheme,
  Drawer,
  Modal,
  NavLink,
  Notification,
  type CSSVariablesResolver,
  type MantineColorsTuple,
  rem,
} from '@mantine/core'

import i18n from './i18n'

// Shades around the prototype's teal #0f5f59 (index 7).
const brand: MantineColorsTuple = [
  '#e3f0ee',
  '#c7e1dd',
  '#a2cec7',
  '#7ab9b0',
  '#52a399',
  '#2e8c81',
  '#167469',
  '#0f5f59',
  '#0b4b46',
  '#0a3f3b',
]

const fontFamily = "'Inter Variable', system-ui, sans-serif"

// Mantine's "×" buttons have no name of their own for screen readers.
const closeButtonProps = { 'aria-label': i18n.t('common.close') }

export const theme = createTheme({
  primaryColor: 'brand',
  primaryShade: 7,
  colors: { brand },
  fontFamily,
  headings: { fontFamily },
  defaultRadius: 'md',
  components: {
    NavLink: NavLink.extend({ styles: { root: { borderRadius: 'var(--mantine-radius-md)' } } }),
    Alert: Alert.extend({ defaultProps: { closeButtonLabel: i18n.t('common.close') } }),
    Modal: Modal.extend({
      defaultProps: { closeButtonProps },
      styles: { title: { fontWeight: 700, fontSize: rem(18) } },
    }),
    Drawer: Drawer.extend({
      defaultProps: { closeButtonProps },
      styles: { title: { fontWeight: 700, fontSize: rem(18) } },
    }),
    Notification: Notification.extend({ defaultProps: { closeButtonProps } }),
  },
})

export const cssVariablesResolver: CSSVariablesResolver = () => ({
  // Neutral, not warm: the salon read the off-white as yellow (FIX-5).
  variables: { '--app-background': '#f5f6f7' },
  light: {},
  dark: {},
})
