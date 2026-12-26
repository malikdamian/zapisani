/** Light colours, so names stay readable in dark text. Same list as backend staff/models.py. */
export const PALETTE = [
  '#FFC9C9',
  '#FCC2D7',
  '#EEBEFA',
  '#D0BFFF',
  '#BAC8FF',
  '#A5D8FF',
  '#99E9F2',
  '#96F2D7',
  '#B2F2BB',
  '#D8F5A2',
  '#FFEC99',
  '#FFD8A8',
]

export const HEX_COLOR = /^#[0-9a-f]{6}$/i

// The text colour of calendar tiles (Mantine's dark text).
const DARK_TEXT = '#212529'

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((start) => {
    const channel = parseInt(hex.slice(start, start + 2), 16) / 255
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** Whether white text on this colour meets the WCAG AA contrast of 4.5:1. */
export function readableWithWhiteText(hex: string): boolean {
  return !HEX_COLOR.test(hex) || 1.05 / (luminance(hex) + 0.05) >= 4.5
}

/** Whether dark text on this colour meets the WCAG AA contrast of 4.5:1. */
export function readableWithDarkText(hex: string): boolean {
  if (!HEX_COLOR.test(hex)) return true
  const contrast = (luminance(hex) + 0.05) / (luminance(DARK_TEXT) + 0.05)
  return contrast >= 4.5
}
