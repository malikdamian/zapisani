/**
 * Where to go after login. Only paths inside the app are allowed, so a crafted link like
 * `/login?next=https://evil.example` cannot send people to another site.
 */
export function safeNextPath(next: string | null | undefined): string {
  if (!next || !next.startsWith('/') || next.startsWith('//') || next.includes('\\')) {
    return '/'
  }
  return next
}
