/** An iCalendar file (RFC 5545), which every phone's calendar can open. */
type Event = { id: string; start: string; end: string; title: string; place: string; text: string }

const stamp = (value: string | Date) =>
  new Date(value).toISOString().replace(/[-:]/g, '').replace(/\.\d+/, '')

const escaped = (text: string) =>
  text
    .replace(/\\/g, '\\\\')
    .replace(/\r?\n/g, '\\n')
    .replace(/([;,])/g, '\\$1')

/** A line has at most 75 bytes; the next one starts with a space. */
function folded(line: string): string {
  const bytes = new TextEncoder()
  const parts = ['']
  for (const character of line) {
    const current = parts[parts.length - 1]
    if (bytes.encode(current + character).length > 75) parts.push(` ${character}`)
    else parts[parts.length - 1] = current + character
  }
  return parts.join('\r\n')
}

export function calendarFile({ id, start, end, title, place, text }: Event, now = new Date()) {
  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//Zapisani//Booking//PL',
    'BEGIN:VEVENT',
    `UID:${id}`,
    `DTSTAMP:${stamp(now)}`,
    `DTSTART:${stamp(start)}`,
    `DTEND:${stamp(end)}`,
    `SUMMARY:${escaped(title)}`,
    ...(place ? [`LOCATION:${escaped(place)}`] : []),
    ...(text ? [`DESCRIPTION:${escaped(text)}`] : []),
    'END:VEVENT',
    'END:VCALENDAR',
  ]
  return lines.map((line) => `${folded(line)}\r\n`).join('')
}

export function saveFile(content: string, name: string, type: string) {
  const address = URL.createObjectURL(new Blob([content], { type }))
  const link = document.createElement('a')
  link.href = address
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(address), 10_000)
}
