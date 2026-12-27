// Clients open the page on mobile data, so its size has a limit. Run after the build.
import { readdirSync, readFileSync } from 'node:fs'
import { gzipSync } from 'node:zlib'

const LIMIT_KB = 230
const folder = new URL('../dist-booking/assets/', import.meta.url)

const files = readdirSync(folder)
  // Loaded only after an error (src/lib/errorReports.ts).
  .filter((name) => /\.(js|css)$/.test(name) && !name.startsWith('sentry-'))
  .map((name) => ({ name, size: gzipSync(readFileSync(new URL(name, folder))).length / 1024 }))
const total = files.reduce((sum, file) => sum + file.size, 0)

for (const { name, size } of files) console.log(`${size.toFixed(1).padStart(7)} kB  ${name}`)
console.log(`${total.toFixed(1).padStart(7)} kB  booking page, gzipped (limit ${LIMIT_KB} kB)`)
if (total > LIMIT_KB) {
  console.error('The booking page is too big. Load the new code later, or agree on a new limit.')
  process.exit(1)
}
