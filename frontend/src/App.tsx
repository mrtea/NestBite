import { NavLink, Navigate, Route, Routes } from 'react-router'
import { SSO_LOGIN_PATH } from './api'
import { Spinner } from './components/ui'
import DayPage from './pages/DayPage'
import FamilyPage from './pages/FamilyPage'
import VendorsPage from './pages/VendorsPage'
import LoginPage from './pages/LoginPage'
import RecipeEditPage from './pages/RecipeEditPage'
import RecipesPage from './pages/RecipesPage'
import SetupPage from './pages/SetupPage'
import ShoppingPage from './pages/ShoppingPage'
import WeekPage from './pages/WeekPage'
import { useApp } from './state'

const TABS = [
  { to: '/', label: 'Woche', icon: '📅' },
  { to: '/rezepte', label: 'Rezepte', icon: '🍲' },
  { to: '/einkauf', label: 'Einkauf', icon: '🛒' },
  { to: '/familie', label: 'Familie', icon: '👪' },
]

export default function App() {
  const { meta, user, loading, sessionExpired } = useApp()

  if (loading) return <Spinner />
  if (!meta && sessionExpired) {
    return (
      <div className="p-8 text-center text-stone-600">
        <p className="mb-4">Die Anmeldung beim Zugangsdienst ist abgelaufen.</p>
        <a className="inline-block rounded-xl bg-brand-600 px-5 py-3 font-semibold text-white" href={SSO_LOGIN_PATH}>
          Neu anmelden
        </a>
        <p className="mt-3 text-sm">Danach diese Seite neu öffnen.</p>
      </div>
    )
  }
  if (!meta) {
    return (
      <p className="p-8 text-center text-stone-600">
        Der Server ist gerade nicht erreichbar. Bitte später erneut öffnen.
      </p>
    )
  }
  if (meta.needs_setup) return <SetupPage />
  if (!user) return <LoginPage />

  return (
    <div className="mx-auto min-h-dvh max-w-2xl px-4 pb-[calc(env(safe-area-inset-bottom)+5.5rem)]">
      <Routes>
        <Route path="/" element={<WeekPage />} />
        <Route path="/tag/:dayId" element={<DayPage />} />
        <Route path="/rezepte" element={<RecipesPage />} />
        <Route path="/rezepte/neu" element={<RecipeEditPage />} />
        <Route path="/rezepte/:recipeId" element={<RecipeEditPage />} />
        <Route path="/einkauf" element={<ShoppingPage />} />
        <Route path="/anbieter" element={<VendorsPage />} />
        <Route path="/familie" element={<FamilyPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>

      <nav className="fixed inset-x-0 bottom-0 z-20 border-t border-stone-200 bg-white/95 pb-[env(safe-area-inset-bottom)] backdrop-blur">
        <div className="mx-auto grid max-w-2xl grid-cols-4">
          {TABS.map((t) => (
            <NavLink
              key={t.to}
              to={t.to}
              end={t.to === '/'}
              className={({ isActive }) =>
                `flex flex-col items-center gap-0.5 py-2 text-xs font-semibold ${isActive ? 'text-brand-700' : 'text-stone-500'}`
              }
            >
              <span className="text-2xl leading-none" aria-hidden>
                {t.icon}
              </span>
              {t.label}
            </NavLink>
          ))}
        </div>
      </nav>
    </div>
  )
}
