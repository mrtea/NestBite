import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, type RecipeStatus, type RecipeSummary } from '../api'
import { Badge, Button, Card, Empty, PageHeader, Spinner } from '../components/ui'
import { minutes, price } from '../format'
import { useApp } from '../state'

const TABS: { status: RecipeStatus; label: string }[] = [
  { status: 'active', label: 'Pool' },
  { status: 'wish', label: 'Wünsche' },
  { status: 'archived', label: 'Archiv' },
]

export default function RecipesPage() {
  const { isParent, categoryLabel } = useApp()
  const navigate = useNavigate()
  const [tab, setTab] = useState<RecipeStatus>('active')
  const [recipes, setRecipes] = useState<RecipeSummary[] | null>(null)
  const [q, setQ] = useState('')

  useEffect(() => {
    setRecipes(null)
    api.recipes(tab).then(setRecipes).catch(() => setRecipes([]))
  }, [tab])

  const list = useMemo(
    () => (recipes ?? []).filter((r) => r.title.toLowerCase().includes(q.trim().toLowerCase())),
    [recipes, q],
  )

  return (
    <>
      <PageHeader title="Rezepte">
        <Button onClick={() => navigate('/rezepte/neu')}>{isParent ? '+ Neu' : '+ Wunsch'}</Button>
      </PageHeader>

      <div className="mb-3 grid grid-cols-3 gap-1 rounded-xl bg-stone-200 p-1">
        {TABS.filter((t) => isParent || t.status !== 'archived').map((t) => (
          <button
            key={t.status}
            onClick={() => setTab(t.status)}
            className={`rounded-lg py-2 text-sm font-semibold ${tab === t.status ? 'bg-white shadow-sm' : 'text-stone-600'}`}
          >
            {t.label}
          </button>
        ))}
      </div>
      <input className="field mb-4" placeholder="Suchen …" value={q} onChange={(e) => setQ(e.target.value)} />

      {!recipes ? (
        <Spinner />
      ) : list.length === 0 ? (
        <Empty>{tab === 'wish' ? 'Keine offenen Wünsche.' : 'Keine Rezepte gefunden.'}</Empty>
      ) : (
        <div className="space-y-2">
          {list.map((r) => (
            <Link key={r.id} to={`/rezepte/${r.id}`} className="block">
              <Card className="flex items-center justify-between gap-3 py-3 active:bg-stone-50">
                <div className="min-w-0">
                  <div className="truncate font-semibold">{r.title}</div>
                  <div className="text-sm text-stone-500">
                    {categoryLabel(r.category_key)} · {price(r.price_level)} · {r.ingredient_count} Zutaten
                    {r.source === 'ai' && ' · ✨ KI'}
                    {r.source === 'import' && ' · 🔗 Link'}
                  </div>
                </div>
                <div className="flex shrink-0 flex-col items-end gap-1">
                  {r.prep_minutes != null && <span className="text-sm text-stone-600">⏱ {minutes(r.prep_minutes)}</span>}
                  {r.ingredient_count === 0 && <Badge tone="red">ohne Zutaten</Badge>}
                </div>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </>
  )
}
