import { useEffect, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import { api, type Recipe, type RecipeDraft, type RecipeInput, type RecipeSource } from '../api'
import { Badge, Button, Card, PageHeader, Spinner, useAction, useToast } from '../components/ui'
import { minutes, price, PRICE_LEVELS } from '../format'
import { useApp } from '../state'

interface Row {
  name: string
  quantity: string // Texteingabe, erlaubt "0,5"
  unit: string
  category_key: string
}

interface Form {
  title: string
  description: string
  prep_minutes: string
  category_key: string
  price_level: number
  source: RecipeSource
  rows: Row[]
}

const EMPTY: Form = { title: '', description: '', prep_minutes: '', category_key: '', price_level: 2, source: 'manual', rows: [] }

function toForm(r: Recipe): Form {
  return {
    title: r.title,
    description: r.description,
    prep_minutes: r.prep_minutes?.toString() ?? '',
    category_key: r.category_key ?? '',
    price_level: r.price_level,
    source: r.source,
    rows: r.ingredients.map((i) => ({
      name: i.name,
      quantity: i.quantity == null ? '' : String(i.quantity).replace('.', ','),
      unit: i.unit,
      category_key: i.category_key ?? '',
    })),
  }
}

function toInput(f: Form): RecipeInput {
  const num = (s: string) => {
    const n = parseFloat(s.replace(',', '.'))
    return Number.isFinite(n) && n >= 0 ? n : null
  }
  return {
    title: f.title.trim(),
    description: f.description.trim(),
    prep_minutes: f.prep_minutes ? Math.round(num(f.prep_minutes) ?? 0) : null,
    category_key: f.category_key || null,
    price_level: f.price_level,
    source: f.source,
    ingredients: f.rows
      .filter((r) => r.name.trim())
      .map((r) => ({ name: r.name.trim(), quantity: num(r.quantity), unit: r.unit.trim(), category_key: r.category_key || null })),
  }
}

function fromDraft(d: RecipeDraft, source: RecipeSource, price_level: number): Form {
  return {
    price_level: d.price_level ?? price_level,
    title: d.title,
    description: d.description,
    prep_minutes: d.prep_minutes?.toString() ?? '',
    category_key: d.category_key,
    source,
    rows: d.ingredients.map((i) => ({
      name: i.name,
      quantity: i.quantity == null ? '' : String(i.quantity).replace('.', ','),
      unit: i.unit,
      category_key: i.category_key,
    })),
  }
}

/** Text mit klickbaren Links (z. B. "Quelle: https://…" beim Import). */
function Linkified({ text }: { text: string }) {
  return (
    <p className="mt-3 whitespace-pre-line">
      {text.split(/(https?:\/\/\S+)/g).map((part, i) =>
        /^https?:\/\//.test(part) ? (
          <a key={i} href={part} target="_blank" rel="noreferrer noopener" className="break-all text-sky-700 underline">
            {part}
          </a>
        ) : (
          part
        ),
      )}
    </p>
  )
}

function IngredientList({ rows }: { rows: { name: string; quantity: string; unit: string }[] }) {
  return (
    <ul className="space-y-1">
      {rows.map((i, n) => (
        <li key={n} className="flex justify-between border-b border-stone-100 py-1">
          <span>{i.name}</span>
          <span className="text-stone-500">{i.quantity ? `${i.quantity} ${i.unit}` : 'nach Bedarf'}</span>
        </li>
      ))}
    </ul>
  )
}

export default function RecipeEditPage() {
  const { recipeId } = useParams()
  const [params] = useSearchParams()
  const forDay = params.get('fuer')
  const weekParam = params.get('woche')
  const navigate = useNavigate()
  const toast = useToast()
  const { meta, user, isParent, categoryLabel } = useApp()
  const [recipe, setRecipe] = useState<Recipe | null>(null)
  const [form, setForm] = useState<Form>(EMPTY)
  const [loading, setLoading] = useState(!!recipeId)
  const [wish, setWish] = useState('')
  const [link, setLink] = useState('')
  const [run, busy] = useAction()

  useEffect(() => {
    if (!recipeId) return
    api
      .recipe(Number(recipeId))
      .then((r) => {
        setRecipe(r)
        setForm(toForm(r))
      })
      .catch(() => toast('Rezept nicht gefunden.', 'error'))
      .finally(() => setLoading(false))
  }, [recipeId, toast])

  if (loading || !meta) return <Spinner />

  const isNew = !recipeId
  const editable = isNew || isParent || (recipe?.status === 'wish' && recipe.created_by === user?.id)
  const set = (patch: Partial<Form>) => setForm({ ...form, ...patch })
  const setRow = (i: number, patch: Partial<Row>) =>
    set({ rows: form.rows.map((r, j) => (i === j ? { ...r, ...patch } : r)) })

  const generate = async () => {
    const text = wish.trim() || form.title.trim()
    if (!text) return toast('Bitte zuerst ein Gericht eintippen.', 'error')
    const d = await run(() => api.aiDraft(text))
    if (!d) return
    setForm(fromDraft(d, 'ai', form.price_level))
    toast('Vorschlag erstellt – bitte kurz prüfen.')
  }

  const importLink = async () => {
    const url = link.trim()
    if (!url) return toast('Bitte zuerst einen Link einfügen.', 'error')
    const d = await run(() => api.importUrl(url))
    if (!d) return
    // Ein bestehender Name (z. B. vom Wunsch eines Kindes) bleibt erhalten.
    setForm({ ...fromDraft(d, 'import', form.price_level), title: form.title.trim() || d.title })
    setLink('')
    toast(`${d.ingredients.length} Zutaten übernommen – bitte kurz prüfen.`)
  }

  const save = async () => {
    const input = toInput(form)
    if (!input.title) return toast('Bitte einen Namen eingeben.', 'error')
    const saved = await run(() => (isNew ? api.createRecipe(input) : api.updateRecipe(Number(recipeId), input)))
    if (!saved) return
    if (isNew && forDay) {
      await run(() => api.nominate(Number(forDay), saved.id), `„${saved.title}“ vorgeschlagen.`)
      navigate(`/tag/${forDay}${weekParam ? `?woche=${weekParam}` : ''}`, { replace: true })
      return
    }
    toast(
      saved.status !== 'wish'
        ? 'Rezept gespeichert.'
        : input.ingredients.length === 0 && meta?.ai_enabled
          ? 'Wunsch gespeichert. Die Zutaten werden automatisch ergänzt.'
          : 'Wunsch gespeichert.',
    )
    if (isNew) navigate(`/rezepte/${saved.id}`, { replace: true })
    else {
      setRecipe(saved)
      setForm(toForm(saved))
    }
  }

  const setStatus = async (fn: () => Promise<Recipe>, msg: string) => {
    const r = await run(fn, msg)
    if (r) setRecipe(r)
  }

  const title = isNew ? (isParent ? 'Neues Rezept' : 'Neuer Wunsch') : editable ? 'Rezept bearbeiten' : 'Rezept'

  return (
    <>
      <PageHeader title={title}>
        <Button variant="ghost" onClick={() => navigate(-1)}>
          ‹ Zurück
        </Button>
      </PageHeader>

      {recipe && (
        <div className="mb-3 flex flex-wrap gap-2">
          {recipe.status === 'wish' && <Badge tone="amber">Wunsch – noch nicht im Pool</Badge>}
          {recipe.status === 'archived' && <Badge>Archiviert</Badge>}
          {recipe.source === 'ai' && <Badge tone="blue">✨ mit KI erstellt</Badge>}
          {recipe.source === 'import' && <Badge tone="blue">🔗 aus Link übernommen</Badge>}
        </div>
      )}

      {!editable && recipe ? (
        <Card>
          <h2 className="text-2xl font-bold">{recipe.title}</h2>
          <p className="text-stone-500">
            {categoryLabel(recipe.category_key)}
            {recipe.prep_minutes != null && ` · ⏱ ${minutes(recipe.prep_minutes)}`}
            {` · ${price(recipe.price_level)}`}
          </p>
          {recipe.description && <Linkified text={recipe.description} />}
          <h3 className="mt-4 mb-2 font-semibold">Zutaten für 4 Personen</h3>
          <IngredientList rows={toForm(recipe).rows} />
        </Card>
      ) : !isParent ? (
        <div className="space-y-4">
          <Card className="space-y-3">
            <label className="font-semibold" htmlFor="wish-title">
              Was möchtest du essen?
            </label>
            <input
              id="wish-title"
              className="field text-lg font-semibold"
              placeholder="z. B. Pfannkuchen mit Apfelmus"
              value={form.title}
              onChange={(e) => set({ title: e.target.value })}
            />
            <textarea
              className="field"
              rows={2}
              placeholder="Noch etwas dazu? (optional)"
              value={form.description}
              onChange={(e) => set({ description: e.target.value })}
            />
            <p className="text-sm text-stone-600">
              {meta.ai_enabled
                ? 'Den Namen reicht! Die Zutaten werden automatisch ergänzt, Mama oder Papa schauen dann noch drüber.'
                : 'Den Namen reicht! Mama oder Papa ergänzen später die Zutaten.'}
            </p>
          </Card>

          {form.rows.length > 0 && (
            <Card>
              <h3 className="mb-2 font-semibold">Zutaten für 4 Personen</h3>
              <IngredientList rows={form.rows} />
            </Card>
          )}

          <Button className="w-full" disabled={busy} onClick={save}>
            {isNew && forDay ? 'Wunsch speichern & vorschlagen' : 'Wunsch speichern'}
          </Button>
        </div>
      ) : (
        <div className="space-y-4">
          <Card className="space-y-2">
            <label className="font-semibold" htmlFor="recipe-link">
              🔗 Rezept aus Link übernehmen
            </label>
            <div className="flex gap-2">
              <input
                id="recipe-link"
                className="field"
                type="url"
                inputMode="url"
                placeholder="https://www.chefkoch.de/rezepte/…"
                value={link}
                onChange={(e) => setLink(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && importLink()}
              />
              <Button disabled={busy} onClick={importLink}>
                {busy ? '…' : 'Holen'}
              </Button>
            </div>
            <p className="text-sm text-stone-600">Zutaten werden auf 4 Personen umgerechnet. Danach kannst du alles anpassen.</p>
          </Card>

          {meta.ai_enabled && (
            <Card className="space-y-2 bg-sky-50 ring-sky-200">
              <label className="font-semibold">✨ Zutaten automatisch vorschlagen</label>
              <div className="flex gap-2">
                <input
                  className="field"
                  placeholder="z. B. Pfannkuchen mit Apfelmus"
                  value={wish}
                  onChange={(e) => setWish(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && generate()}
                />
                <Button disabled={busy} onClick={generate}>
                  {busy ? '…' : 'Los'}
                </Button>
              </div>
              <p className="text-sm text-stone-600">Mengen für 4 Personen. Danach kannst du alles anpassen.</p>
            </Card>
          )}

          <Card className="space-y-3">
            <input className="field text-lg font-semibold" placeholder="Name des Gerichts" value={form.title} onChange={(e) => set({ title: e.target.value })} />
            <div className="flex gap-2">
              <input
                className="field"
                inputMode="numeric"
                placeholder="Minuten"
                value={form.prep_minutes}
                onChange={(e) => set({ prep_minutes: e.target.value.replace(/\D/g, '') })}
              />
              <select className="field" value={form.category_key} onChange={(e) => set({ category_key: e.target.value })}>
                <option value="">Kategorie …</option>
                {meta.categories.map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <div className="mb-1 text-sm font-semibold">Preis</div>
              <div className="grid grid-cols-3 gap-1 rounded-xl bg-stone-200 p-1" role="radiogroup" aria-label="Preisstufe">
                {PRICE_LEVELS.map((p) => (
                  <button
                    key={p.value}
                    type="button"
                    role="radio"
                    aria-checked={form.price_level === p.value}
                    onClick={() => set({ price_level: p.value })}
                    className={`rounded-lg py-1.5 text-sm font-semibold ${form.price_level === p.value ? 'bg-white shadow-sm' : 'text-stone-600'}`}
                  >
                    {p.label} <span className="font-normal text-stone-500">{p.hint}</span>
                  </button>
                ))}
              </div>
              {recipe?.status === 'wish' && (
                <p className="mt-1 text-sm text-stone-500">
                  {recipe.source === 'ai' ? '✨ Von der KI geschätzt. ' : ''}Vor dem Übernehmen in den Pool bitte den Preis prüfen.
                </p>
              )}
            </div>
            <textarea className="field" rows={3} placeholder="Kurzbeschreibung (optional)" value={form.description} onChange={(e) => set({ description: e.target.value })} />
          </Card>

          <Card className="space-y-3">
            <h3 className="font-semibold">Zutaten für 4 Personen</h3>
            {form.rows.map((r, i) => (
              <div key={i} className="space-y-2 border-b border-stone-100 pb-3 last:border-0">
                <div className="flex gap-2">
                  <input className="field" placeholder="Zutat" value={r.name} onChange={(e) => setRow(i, { name: e.target.value })} />
                  <button className="px-2 text-stone-400" aria-label="Zutat entfernen" onClick={() => set({ rows: form.rows.filter((_, j) => j !== i) })}>
                    ✕
                  </button>
                </div>
                <div className="grid grid-cols-[5rem_5rem_1fr] gap-2">
                  <input className="field" inputMode="decimal" placeholder="Menge" value={r.quantity} onChange={(e) => setRow(i, { quantity: e.target.value })} />
                  <input className="field" list="units" placeholder="Einheit" value={r.unit} onChange={(e) => setRow(i, { unit: e.target.value })} />
                  <select className="field" value={r.category_key} onChange={(e) => setRow(i, { category_key: e.target.value })}>
                    <option value="">wie Gericht</option>
                    {meta.categories.map((c) => (
                      <option key={c.key} value={c.key}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            ))}
            <datalist id="units">
              {meta.units.map((u) => (
                <option key={u} value={u} />
              ))}
            </datalist>
            <Button
              variant="secondary"
              className="w-full"
              onClick={() => set({ rows: [...form.rows, { name: '', quantity: '', unit: 'g', category_key: '' }] })}
            >
              + Zutat
            </Button>
          </Card>

          <Button className="w-full" disabled={busy} onClick={save}>
            {isNew && forDay ? 'Speichern & vorschlagen' : 'Speichern'}
          </Button>
        </div>
      )}

      {isParent && recipe && (
        <div className="mt-4 grid gap-2">
          {recipe.status !== 'active' && (
            <Button variant="secondary" disabled={busy} onClick={() => setStatus(() => api.activateRecipe(recipe.id), 'In den Pool übernommen.')}>
              {recipe.status === 'wish' ? 'In den Rezept-Pool übernehmen' : 'Wiederherstellen'}
            </Button>
          )}
          {recipe.status !== 'archived' && (
            <Button variant="ghost" className="text-red-700" disabled={busy} onClick={() => setStatus(() => api.archiveRecipe(recipe.id), 'Archiviert.')}>
              Archivieren
            </Button>
          )}
        </div>
      )}
    </>
  )
}
