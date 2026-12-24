/** 4 to 6 digits, as the API checks. */
export function isPin(text: string): boolean {
  return /^[0-9]{4,6}$/.test(text)
}
