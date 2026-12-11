import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { api, type Proposal, type RecipeSummary, type VoteKind, type Week } from '../api'
import { Avatar, Badge, Button, Card, Empty, PageHeader, Sheet, Spinner, useAction } from '../components/ui'
import { minutes, price, shortDate, weekday } from '../format'
import { useApp } from '../state'
import { useWeek } from '../useWeek'
import OrderSection from './OrderSection'
import { DayStatusBadge } from './WeekPage'

export default function DayPage() {
  const { dayId } = useParams()
  const navigate = useNavigate()
  const { isParent, user, userById, meta } = useApp()
  const { week, setWeek, error } = useWeek()
  const [run, busy] = useAction()
  const [params, setParams] = useSearchParams()
  // ?vorschlagen=1 kommt aus der Wochenübersicht ("tippen zum Wünschen")
  const [picker, setPicker] = useState(() => params.get('vorschlagen') === '1')
  const [note, setNote] = useState<string | null>(null) // null = Notiz wird nicht bearbeitet

  const day = week?.days.find((d) => d.id === Number(dayId))
  const query = week && week.week_start !== meta?.next_week_start ? `?woche=${week.week_start}` : ''

  if (error) return <Empty>Konnte nicht geladen werden.</Empty>
  if (!week) return <Spinner />
  if (!day) {
    return (
      <Empty>
        Tag nicht gefunden. <Link to="/" className="text-brand-700 underline">Zur Woche</Link>
      </Empty>
    )
  }

  const editable = week.status === 'planning' && day.status !== 'fixed'
  const isOrderDay = day.order !== null
  const canEditNote = isParent && week.status === 'planning'
  const apply = async (fn: () => Promise<Week>, msg?: string) => {
    const w = await run(fn, msg)
    if (w) setWeek(w)
  }

  const closePicker = () => {
    setPicker(false)
    if (params.has('vorschlagen')) {
      params.delete('vorschlagen')
      setParams(params, { replace: true })
    }
  }
  const saveNote = async () => {
    if (note === null) return
    const w = await run(() => api.setNote(day.id, note), note.trim() ? 'Notiz gespeichert.' : 'Notiz entfernt.')
    if (w) {
      setWeek(w)
      setNote(null)
    }
  }

  const vote = (p: Proposal, kind: VoteKind) => apply(() => api.vote(p.id, p.my_vote === kind ? null : kind))
  const veto = (p: Proposal) => {
    const reason = prompt(`Veto gegen „${p.recipe.title}“? Begründung (optional):`)
    if (reason === null) return
    apply(() => api.veto(p.id, reason), 'Veto eingelegt.')
  }

  const decisionText = () => {
    const who = userById(day.decided_by)?.name ?? 'Eltern'
    if (day.decision === 'votes') return 'per Mehrheit'
    if (day.decision === 'tiebreak') return `Patt – entschieden von ${who}`
    return `entschieden von ${who}`
  }

  return (
    <>
      <PageHeader title={`${weekday(day.date)}, ${shortDate(day.date)}`}>
        <Button variant="ghost" onClick={() => navigate(`/${query}`)}>
          ‹ Woche
        </Button>
      </PageHeader>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <DayStatusBadge day={day} />
        <span className="text-sm text-stone-500">
          {isOrderDay ? '🍕 Bestelltag' : 'Hauptmahlzeit ab 16 Uhr · 4 Personen'}
        </span>
      </div>

      {day.note && <p className="mb-4 text-amber-700">📌 {day.note}</p>}

      {isOrderDay && <OrderSection day={day} apply={apply} busy={busy} />}

      {isOrderDay && isParent && week.status === 'planning' && (
        <button
          className="mt-6 block text-sm text-stone-500 underline"
          onClick={() =>
            confirm('Bestelltag aufheben? Vorschläge, Stimmen und Bestellungen dieses Tages gehen verloren.') &&
            apply(() => api.removeOrderDay(day.id), 'Wieder ein Kochtag.')
          }
        >
          Doch kochen statt bestellen
        </button>
      )}

      {!isOrderDay && editable && (
        <>
          <Button className="mb-1 w-full" disabled={week.my_proposals_left === 0} onClick={() => setPicker(true)}>
            + Gericht vorschlagen
          </Button>
          <div className="mb-4 space-y-0.5 text-center text-sm text-stone-500">
            {week.my_proposals_left != null && (
              <p>
                {week.my_proposals_left === 0
                  ? 'Deine Vorschläge für diese Woche sind aufgebraucht. Zieh einen zurück, um etwas Neues vorzuschlagen.'
                  : `Du kannst diese Woche noch ${week.my_proposals_left} Gericht${week.my_proposals_left === 1 ? '' : 'e'} vorschlagen.`}
              </p>
            )}
            <p>{`Teure Gerichte (€€€): ${week.expensive_used} von ${week.expensive_max}.`}</p>
          </div>
        </>
      )}

      {!isOrderDay && day.chosen && (
        <Card className="mb-4 bg-brand-50 ring-brand-200">
          <div className="text-sm font-semibold text-brand-800">Es gibt:</div>
          <Link to={`/rezepte/${day.chosen.id}`} className="text-2xl font-bold">
            {day.chosen.title}
          </Link>
          <div className="mt-1 text-sm text-stone-600">
            {day.chosen.prep_minutes != null && `⏱ ${minutes(day.chosen.prep_minutes)} · `}
            {decisionText()}
          </div>
          {isParent && week.status === 'planning' && (
            <Button variant="secondary" className="mt-3" disabled={busy} onClick={() => apply(() => api.reopenDay(day.id))}>
              Wieder zur Abstimmung öffnen
            </Button>
          )}
        </Card>
      )}

      {!isOrderDay && day.tie && isParent && (
        <Card className="mb-4 bg-amber-50 ring-amber-200">
          <b>Patt!</b> Mehrere Gerichte haben gleich viele Punkte. Wähle unten mit „Nehmen“ eines aus.
        </Card>
      )}

      <div className="space-y-3">
        {!isOrderDay && day.proposals.map((p) => (
          <ProposalCard
            key={p.id}
            p={p}
            chosen={p.id === day.chosen_proposal_id}
            editable={editable}
            canRemove={editable && (isParent || p.proposed_by === user?.id)}
            isParent={isParent && week.status === 'planning'}
            busy={busy}
            onVote={(k) => vote(p, k)}
            onVeto={() => veto(p)}
            onLiftVeto={() => apply(() => api.liftVeto(p.id))}
            onChoose={() => apply(() => api.decide(day.id, p.id), 'Tag fixiert.')}
            onRemove={() => confirm('Vorschlag zurückziehen?') && apply(() => api.removeProposal(p.id))}
          />
        ))}
        {!isOrderDay && day.proposals.length === 0 && (
          <Empty>{editable ? 'Noch keine Vorschläge. Schlag oben ein Gericht vor!' : 'Keine Vorschläge.'}</Empty>
        )}
      </div>

      {!isOrderDay && editable && isParent && day.proposals.length > 0 && !day.tie && (
        <Button variant="secondary" className="mt-6 w-full" disabled={busy} onClick={() => apply(() => api.decide(day.id), 'Tag fixiert.')}>
          Per Mehrheit fixieren
        </Button>
      )}

      {!isOrderDay && editable && isParent && day.proposals.length === 0 && (
        <Button
          variant="secondary"
          className="mt-6 w-full"
          disabled={busy}
          onClick={() => apply(() => api.makeOrderDay(day.id), 'Bestelltag angelegt.')}
        >
          🍕 Bestellen statt kochen
        </Button>
      )}

      {canEditNote &&
        (note === null ? (
          <button className="mt-6 text-sm text-stone-500 underline" onClick={() => setNote(day.note)}>
            {day.note ? '📌 Tagesnotiz bearbeiten' : '📌 Tagesnotiz hinzufügen'}
          </button>
        ) : (
          <Card className="mt-6 space-y-2">
            <label className="font-semibold" htmlFor="day-note">
              📌 Tagesnotiz
            </label>
            <p className="text-sm text-stone-600">
              Was an diesem Tag los ist, z. B. Homeoffice oder Training bis 18 Uhr. Steht in der Wochenübersicht.
            </p>
            <input
              id="day-note"
              className="field"
              autoFocus
              maxLength={120}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && saveNote()}
            />
            <div className="flex gap-2">
              <Button disabled={busy} onClick={saveNote}>
                Speichern
              </Button>
              <Button variant="ghost" onClick={() => setNote(null)}>
                Abbrechen
              </Button>
            </div>
          </Card>
        ))}

      <RecipePicker
        open={picker}
        onClose={closePicker}
        exclude={day.proposals.map((p) => p.recipe.id)}
        onPick={async (r) => {
          closePicker()
          await apply(() => api.nominate(day.id, r.id), `„${r.title}“ vorgeschlagen.`)
        }}
        onNewWish={() => navigate(`/rezepte/neu?fuer=${day.id}${query.replace('?', '&')}`)}
      />
    </>
  )
}

function ProposalCard(props: {
  p: Proposal
  chosen: boolean
  editable: boolean
  canRemove: boolean
  isParent: boolean
  busy: boolean
  onVote: (k: VoteKind) => void
  onVeto: () => void
  onLiftVeto: () => void
  onChoose: () => void
  onRemove: () => void
}) {
  const { p, chosen, editable, isParent, busy } = props
  const { userById } = useApp()
  const proposer = userById(p.proposed_by)
  const canVote = editable && !p.vetoed

  return (
    <Card className={`${p.vetoed ? 'opacity-60' : ''} ${chosen ? 'ring-2 ring-brand-500' : ''}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <Link to={`/rezepte/${p.recipe.id}`} className={`text-lg font-semibold ${p.vetoed ? 'line-through' : ''}`}>
            {p.recipe.title}
          </Link>
          <div className="mt-0.5 flex flex-wrap items-center gap-2 text-sm text-stone-500">
            {p.recipe.prep_minutes != null && <span>⏱ {minutes(p.recipe.prep_minutes)}</span>}
            <PriceBadge level={p.recipe.price_level} />
            {p.recipe.status === 'wish' && <Badge tone="amber">Wunsch</Badge>}
            {p.recipe.ingredient_count === 0 && <Badge tone="red">ohne Zutaten</Badge>}
            {proposer && <span>von {proposer.name}</span>}
          </div>
        </div>
        <div className="text-right">
          <div className="text-2xl font-bold">{p.score}</div>
          <div className="text-xs text-stone-500">Punkte</div>
        </div>
      </div>

      {p.limit_hint && editable && (
        <p className="mt-2 text-sm text-amber-800">
          ⚠️ {p.limit_hint} {isParent ? 'Du kannst es trotzdem mit „Nehmen“ wählen.' : 'Gewinnt nicht per Mehrheit.'}
        </p>
      )}

      {p.vetoed && (
        <p className="mt-2 text-sm font-medium text-red-700">
          🚫 Veto{p.veto_reason ? `: ${p.veto_reason}` : ''}
        </p>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-1.5">
        {p.voters.map((v) => {
          const u = userById(v.user_id)
          return u ? (
            <span key={v.user_id} className="relative">
              <Avatar user={u} size="sm" />
              {v.kind === 'favorite' && <span className="absolute -top-1.5 -right-1.5 text-xs">⭐</span>}
            </span>
          ) : null
        })}
      </div>

      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          variant={p.my_vote === 'up' ? 'primary' : 'secondary'}
          disabled={!canVote || busy}
          onClick={() => props.onVote('up')}
          aria-pressed={p.my_vote === 'up'}
        >
          👍 {p.ups}
        </Button>
        <Button
          variant={p.my_vote === 'favorite' ? 'primary' : 'secondary'}
          disabled={!canVote || busy}
          onClick={() => props.onVote('favorite')}
          aria-pressed={p.my_vote === 'favorite'}
          title="Favorit: 2 Punkte, einer pro Tag"
        >
          ⭐ {p.favorites}
        </Button>
        {isParent && !p.vetoed && !chosen && (
          <Button variant="secondary" disabled={busy} onClick={props.onChoose}>
            Nehmen
          </Button>
        )}
        {isParent &&
          (p.vetoed ? (
            <Button variant="ghost" disabled={busy} onClick={props.onLiftVeto}>
              Veto aufheben
            </Button>
          ) : (
            <Button variant="ghost" className="text-red-700" disabled={busy} onClick={props.onVeto}>
              Veto
            </Button>
          ))}
        {props.canRemove && (
          <Button variant="ghost" className="ml-auto text-stone-500" disabled={busy} onClick={props.onRemove} aria-label="Zurückziehen">
            🗑
          </Button>
        )}
      </div>
    </Card>
  )
}

function RecipePicker(props: {
  open: boolean
  onClose: () => void
  exclude: number[]
  onPick: (r: RecipeSummary) => void
  onNewWish: () => void
}) {
  const [recipes, setRecipes] = useState<RecipeSummary[] | null>(null)
  const [q, setQ] = useState('')

  useEffect(() => {
    if (props.open) api.recipes().then(setRecipes).catch(() => setRecipes([]))
  }, [props.open])

  const list = useMemo(
    () =>
      (recipes ?? [])
        .filter((r) => !props.exclude.includes(r.id))
        .filter((r) => r.title.toLowerCase().includes(q.trim().toLowerCase())),
    [recipes, q, props.exclude],
  )

  return (
    <Sheet open={props.open} onClose={props.onClose} title="Gericht vorschlagen">
      <input className="field mb-3" placeholder="Suchen …" value={q} onChange={(e) => setQ(e.target.value)} />
      <Button variant="secondary" className="mb-3 w-full" onClick={props.onNewWish}>
        ✨ Neuen Wunsch eintragen
      </Button>
      {!recipes ? (
        <Spinner />
      ) : (
        <ul className="divide-y divide-stone-100">
          {list.map((r) => (
            <li key={r.id}>
              <button className="flex w-full items-center justify-between gap-2 py-3 text-left active:bg-stone-50" onClick={() => props.onPick(r)}>
                <span className="font-medium">{r.title}</span>
                <span className="flex shrink-0 items-center gap-2 text-sm text-stone-500">
                  <PriceBadge level={r.price_level} />
                  {r.status === 'wish' && <Badge tone="amber">Wunsch</Badge>}
                  {minutes(r.prep_minutes)}
                </span>
              </button>
            </li>
          ))}
          {list.length === 0 && <Empty>Nichts gefunden – trag einen neuen Wunsch ein!</Empty>}
        </ul>
      )}
    </Sheet>
  )
}

function PriceBadge({ level }: { level: number }) {
  if (level >= 3) return <Badge tone="red">{price(level)}</Badge>
  return <span className="text-stone-500">{price(level)}</span>
}
