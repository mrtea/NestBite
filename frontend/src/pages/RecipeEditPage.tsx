import { useEffect, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import { api, type Recipe, type RecipeInput, type RecipeSource } from '../api'
import { Badge, Button, Card, PageHeader, Spinner, useAction, useToast } from '../components/ui'
import { minutes } from '../format'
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
  source: RecipeSource
  rows: Row[]
}

const EMPTY: Form = { title: '', description: '', prep_minutes: '', category_key: '', source: 'manual', rows: [] }

function toForm(r: Recipe): Form {
  return {
    title: r.title,
    description: r.description,
    prep_minutes: r.prep_minutes?.toString() ?? '',
    category_key: r.category_key ?? '',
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
    source: f.source,
    ingredients: f.rows
      .filter((r) => r.name.trim())
      .map((r) => ({ name: r.name.trim(), quantity: num(r.quantity), unit: r.unit.trim(), category_key: r.category_key || null })),
  }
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
    setForm({
      title: d.title,
      description: d.description,
      prep_minutes: d.prep_minutes?.toString() ?? '',
      category_key: d.category_key,
      source: 'ai',
      rows: d.ingredients.map((i) => ({
        name: i.name,
        quantity: i.quantity == null ? '' : String(i.quantity).replace('.', ','),
        unit: i.unit,
        category_key: i.category_key,
      })),
    })
    toast('Vorschlag erstellt – bitte kurz prüfen.')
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
    toast(saved.status === 'wish' ? 'Wunsch gespeichert.' : 'Rezept gespeichert.')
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
        </div>
      )}

      {!editable && recipe ? (
        <Card>
          <h2 className="text-2xl font-bold">{recipe.title}</h2>
          <p className="text-stone-500">
            {categoryLabel(recipe.category_key)}
            {recipe.prep_minutes != null && ` · ⏱ ${minutes(recipe.prep_minutes)}`}
          </p>
          {recipe.description && <p className="mt-3">{recipe.description}</p>}
          <h3 className="mt-4 mb-2 font-semibold">Zutaten für 4 Personen</h3>
          <ul className="space-y-1">
            {recipe.ingredients.map((i) => (
              <li key={i.id} className="flex justify-between border-b border-stone-100 py-1">
                <span>{i.name}</span>
                <span className="text-stone-500">
                  {i.quantity != null ? `${String(i.quantity).replace('.', ',')} ${i.unit}` : 'nach Bedarf'}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      ) : (
        <div className="space-y-4">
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
            <textarea className="field" rows={2} placeholder="Kurzbeschreibung (optional)" value={form.description} onChange={(e) => set({ description: e.target.value })} />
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
