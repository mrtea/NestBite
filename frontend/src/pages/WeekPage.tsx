import { Link, useNavigate } from 'react-router'
import { api, type Day, type Week } from '../api'
import { Badge, Button, Card, PageHeader, Spinner, useAction, useToast } from '../components/ui'
import { minutes, shortDate, weekLabel, weekday } from '../format'
import { useApp } from '../state'
import { useWeek } from '../useWeek'

export function DayStatusBadge({ day }: { day: Day }) {
  if (day.status === 'fixed') return <Badge tone="green">Fixiert</Badge>
  if (day.tie) return <Badge tone="amber">Patt</Badge>
  if (day.status === 'voting') return <Badge tone="blue">Abstimmung</Badge>
  return <Badge>Offen</Badge>
}

export function WeekStatusBadge({ week }: { week: Week }) {
  if (week.status === 'synced') return <Badge tone="green">An Bring! gesendet</Badge>
  if (week.status === 'fixed') return <Badge tone="green">Fixiert</Badge>
  return <Badge tone="blue">In Planung</Badge>
}

function OrderLine({ order }: { order: NonNullable<Day['order']> }) {
  if (order.status === 'voting') {
    const top = order.proposals.filter((p) => p.is_leader)
    return (
      <div className="text-stone-600">
        🍕 Bestellen
        <span className="text-sm text-stone-400">
          {' '}
          · {top.length ? top.map((p) => p.vendor.name).join(' / ') : 'Anbieter wählen'}
        </span>
      </div>
    )
  }
  return (
    <div className="flex items-baseline justify-between gap-2">
      <span className="text-lg font-semibold">🍕 {order.vendor?.name}</span>
      <span className="text-sm text-stone-500">
        {order.status === 'placed' ? 'bestellt' : `${order.summary.count} Stück bestellt`}
      </span>
    </div>
  )
}

function PrepTime({ value }: { value: number | null }) {
  if (value == null) return null
  return (
    <span className={`text-sm ${value <= 30 ? 'font-semibold text-brand-700' : 'text-stone-500'}`}>
      ⏱ {minutes(value)}
      {value <= 30 && ' · schnell'}
    </span>
  )
}

export default function WeekPage() {
  const { meta, isParent, user } = useApp()
  const { week, setWeek, reload, error, goTo } = useWeek()
  const [run, busy] = useAction()
  const toast = useToast()
  const navigate = useNavigate()

  if (error) return <p className="p-8 text-center text-stone-600">Woche konnte nicht geladen werden.</p>
  if (!week || !meta) return <Spinner />

  const isPlanningWeek = week.week_start === meta.next_week_start
  const allFixed = week.days.every((d) => d.status === 'fixed')
  const query = isPlanningWeek ? '' : `?woche=${week.week_start}`

  const autoDecide = async () => {
    const r = await run(() => api.autoDecide(week.id))
    if (!r) return
    await reload()
    const parts = [`${r.decided.length} Tag(e) fixiert`]
    if (r.ties.length) parts.push(`${r.ties.length} im Patt`)
    if (r.empty.length) parts.push(`${r.empty.length} ohne Vorschlag`)
    if (r.blocked.length) parts.push(`${r.blocked.length} über einer Grenze (bitte selbst wählen)`)
    toast(parts.join(', '))
  }

  const fixWeek = async () => {
    const r = await run(() => api.fixWeek(week.id), 'Woche fixiert, Einkaufsliste erstellt.')
    if (!r) return
    setWeek(r.week)
    r.warnings.forEach((w) => toast(w, 'error'))
  }

  const reopen = async () => {
    if (!confirm('Woche wieder öffnen? Die Einkaufsliste wird beim nächsten Fixieren neu berechnet.')) return
    const w = await run(() => api.reopenWeek(week.id))
    if (w) setWeek(w)
  }

  return (
    <>
      <PageHeader title={isPlanningWeek ? 'Nächste Woche' : 'Woche'}>
        <span className="text-sm text-stone-500">Hallo {user?.name}</span>
      </PageHeader>

      <div className="mb-4 flex items-center justify-between gap-2">
        <Button variant="secondary" aria-label="Vorherige Woche" onClick={() => goTo(week.prev_start)}>
          ‹
        </Button>
        <div className="text-center">
          <div className="font-semibold">{weekLabel(week.week_start, week.week_end)}</div>
          <WeekStatusBadge week={week} />
        </div>
        <Button variant="secondary" aria-label="Nächste Woche" onClick={() => goTo(week.next_start)}>
          ›
        </Button>
      </div>
      {!isPlanningWeek && (
        <Button variant="ghost" className="mb-2 w-full" onClick={() => goTo(meta.next_week_start)}>
          Zur Planungswoche
        </Button>
      )}

      <div className="space-y-3">
        {week.days.map((day) => {
          const isToday = day.date === meta.today
          const top = day.proposals.filter((p) => p.is_leader && !p.vetoed)
          // Leerer Tag in der Planung: direkt die Gerichtsauswahl öffnen
          const pickNow = week.status === 'planning' && !day.chosen && !day.order && day.proposals.length === 0
          const to = `/tag/${day.id}${query}${pickNow ? `${query ? '&' : '?'}vorschlagen=1` : ''}`
          return (
            <Link key={day.id} to={to} className="block">
              <Card className={`active:bg-stone-50 ${isToday ? 'ring-2 ring-brand-500' : ''}`}>
                <div className="mb-1 flex items-center justify-between">
                  <div>
                    <span className="font-bold">{weekday(day.date)}</span>{' '}
                    <span className="text-stone-500">{shortDate(day.date)}</span>
                    {isToday && <span className="ml-2 text-sm font-semibold text-brand-700">heute ab 16 Uhr</span>}
                  </div>
                  <DayStatusBadge day={day} />
                </div>
                {day.note && <div className="mb-1 text-sm text-amber-700">📌 {day.note}</div>}
                {day.order ? (
                  <OrderLine order={day.order} />
                ) : day.chosen ? (
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="text-lg font-semibold">{day.chosen.title}</span>
                    <PrepTime value={day.chosen.prep_minutes} />
                  </div>
                ) : day.proposals.length ? (
                  <div className="text-stone-600">
                    {top.length > 0 ? top.map((p) => p.recipe.title).join(' / ') : 'Alle Vorschläge mit Veto'}
                    <span className="text-sm text-stone-400">
                      {' '}
                      · {day.proposals.length} Vorschlag{day.proposals.length > 1 ? 'e' : ''}
                    </span>
                  </div>
                ) : (
                  <div className="text-stone-400">Noch kein Vorschlag – tippen zum Wünschen</div>
                )}
              </Card>
            </Link>
          )
        })}
      </div>

      {isParent && (
        <Card className="mt-6 space-y-3">
          <h2 className="font-bold">Eltern</h2>
          {week.status === 'planning' ? (
            <>
              <Button variant="secondary" className="w-full" disabled={busy || allFixed} onClick={autoDecide}>
                Tage mit klarer Mehrheit fixieren
              </Button>
              <Button className="w-full" disabled={busy || !allFixed} onClick={fixWeek}>
                Woche fixieren & Einkaufsliste erstellen
              </Button>
              {!allFixed && <p className="text-sm text-stone-500">Zum Fixieren müssen alle 7 Tage fixiert sein.</p>}
              <Button variant="ghost" className="w-full" onClick={() => navigate('/anbieter')}>
                🍕 Anbieter & Speisekarten
              </Button>
              <p className="text-sm text-stone-500">
                Teure Gerichte (€€€) diese Woche: {week.expensive_used} von {week.expensive_max}
              </p>
            </>
          ) : (
            <>
              <Button className="w-full" onClick={() => navigate(`/einkauf${query}`)}>
                Zur Einkaufsliste
              </Button>
              <Button variant="secondary" className="w-full" disabled={busy} onClick={reopen}>
                Woche wieder öffnen
              </Button>
              <Button variant="ghost" className="w-full" onClick={() => navigate('/anbieter')}>
                🍕 Anbieter & Speisekarten
              </Button>
            </>
          )}
        </Card>
      )}
    </>
  )
}
