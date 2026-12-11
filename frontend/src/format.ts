// Datums- und Anzeigehilfen (deutsch).

const WEEKDAYS = ['Sonntag', 'Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag']

export function parseDate(iso: string): Date {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d)
}

export function weekday(iso: string): string {
  return WEEKDAYS[parseDate(iso).getDay()]
}

export function shortDate(iso: string): string {
  const d = parseDate(iso)
  return `${d.getDate()}.${d.getMonth() + 1}.`
}

export function weekLabel(start: string, end: string): string {
  return `${shortDate(start)} – ${shortDate(end)}`
}

export function minutes(m: number | null): string {
  if (m == null) return ''
  if (m < 60) return `${m} min`
  const h = Math.floor(m / 60)
  const rest = m % 60
  return rest ? `${h} h ${rest} min` : `${h} h`
}

export const PRICE_LEVELS = [
  { value: 1, label: '€', hint: 'günstig' },
  { value: 2, label: '€€', hint: 'normal' },
  { value: 3, label: '€€€', hint: 'teuer' },
]

export function price(level: number): string {
  return '€'.repeat(Math.min(3, Math.max(1, level)))
}

export function dateTime(iso: string | null): string {
  if (!iso) return ''
  return new Date(iso).toLocaleString('de-DE', {
    weekday: 'short',
    day: 'numeric',
    month: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function isoToday(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export const AVATAR_COLORS = ['#16a34a', '#2563eb', '#db2777', '#ea580c', '#7c3aed', '#0891b2', '#ca8a04', '#dc2626']

export function euro(cents: number | null): string {
  return cents == null ? '–' : `${(cents / 100).toFixed(2).replace('.', ',')} €`
}
