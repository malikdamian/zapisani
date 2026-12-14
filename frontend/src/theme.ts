import {
  createTheme,
  Drawer,
  Modal,
  NavLink,
  type CSSVariablesResolver,
  type MantineColorsTuple,
  rem,
} from '@mantine/core'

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

export const theme = createTheme({
  primaryColor: 'brand',
  primaryShade: 7,
  colors: { brand },
  fontFamily,
  headings: { fontFamily },
  defaultRadius: 'md',
  components: {
    NavLink: NavLink.extend({ styles: { root: { borderRadius: 'var(--mantine-radius-md)' } } }),
    Modal: Modal.extend({ styles: { title: { fontWeight: 700, fontSize: rem(18) } } }),
    Drawer: Drawer.extend({ styles: { title: { fontWeight: 700, fontSize: rem(18) } } }),
  },
})

export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: { '--app-background': '#f6f6f3' },
  light: {},
  dark: {},
})
