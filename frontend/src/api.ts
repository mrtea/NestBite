// Typisierter Client für die FastAPI-Backend-API (/api).

export type Role = 'parent' | 'child'
export type VoteKind = 'up' | 'favorite'
export type RecipeStatus = 'wish' | 'active' | 'archived'
export type RecipeSource = 'manual' | 'ai' | 'import'
export type DayStatus = 'open' | 'voting' | 'fixed'
export type WeekStatus = 'planning' | 'fixed' | 'synced'
export type Decision = 'votes' | 'tiebreak' | 'parent'

export interface User {
  id: number
  name: string
  role: Role
  color: string
}

export interface Category {
  key: string
  label: string
  sort_order: number
}

export interface Meta {
  needs_setup: boolean
  ai_enabled: boolean
  bring_enabled: boolean
  bring_list_name: string
  categories: Category[]
  units: string[]
  today: string
  next_week_start: string
}

export interface Ingredient {
  id?: number
  name: string
  quantity: number | null
  unit: string
  category_key: string | null
}

export interface RecipeSummary {
  id: number
  title: string
  prep_minutes: number | null
  category_key: string | null
  price_level: number // 1 = €, 2 = €€, 3 = €€€
  status: RecipeStatus
  source: RecipeSource
  created_by: number | null
  ingredient_count: number
}

export interface Recipe extends RecipeSummary {
  description: string
  ingredients: Ingredient[]
}

export interface RecipeInput {
  title: string
  description: string
  prep_minutes: number | null
  category_key: string | null
  source: RecipeSource
  price_level?: number // nur Eltern; Kinder lassen es weg
  ingredients: Ingredient[]
}

export interface Proposal {
  id: number
  recipe: RecipeSummary
  proposed_by: number | null
  vetoed: boolean
  vetoed_by: number | null
  veto_reason: string
  score: number
  ups: number
  favorites: number
  voters: { user_id: number; kind: VoteKind }[]
  my_vote: VoteKind | null
  is_leader: boolean
  limit_hint: string | null
}

export type OrderStatus = 'voting' | 'ordering' | 'placed'

export interface VendorSummary {
  id: number
  name: string
  url: string
  phone: string
  delivers: boolean
  note: string
}

export interface Vendor extends VendorSummary {
  menu_url: string
  menu_imported_at: string | null
  menu_count: number
}

export interface MenuItem {
  id: number
  section: string
  number: string
  name: string
  variant: string
  description: string
  price_cents: number | null
  label: string
}

export interface VendorDetail extends Vendor {
  menu: MenuItem[]
}

export interface VendorProposal {
  id: number
  vendor: VendorSummary
  proposed_by: number | null
  score: number
  ups: number
  favorites: number
  voters: { user_id: number; kind: VoteKind }[]
  my_vote: VoteKind | null
  is_leader: boolean
}

export interface OrderItem {
  id: number
  user_id: number
  menu_item_id: number | null
  name: string
  price_cents: number | null
  quantity: number
  note: string
}

export interface Order {
  id: number
  status: OrderStatus
  vendor: VendorSummary | null
  orderer_id: number | null
  decided_by: number | null
  placed_at: string | null
  tie: boolean
  proposals: VendorProposal[]
  items: OrderItem[]
  summary: {
    lines: { name: string; note: string; quantity: number; price_cents: number | null; total_cents: number | null }[]
    total_cents: number | null
    count: number
    text: string
  }
}

export interface Day {
  id: number
  date: string
  note: string
  status: DayStatus
  chosen_proposal_id: number | null
  chosen: RecipeSummary | null
  decision: Decision | null
  decided_by: number | null
  tie: boolean
  proposals: Proposal[]
  order: Order | null // gesetzt an Bestelltagen
}

export interface Week {
  id: number
  week_start: string
  week_end: string
  status: WeekStatus
  fixed_at: string | null
  synced_at: string | null
  prev_start: string
  next_start: string
  days: Day[]
  expensive_used: number
  expensive_max: number
  my_proposals_left: number | null
}

export interface ShoppingItem {
  id: number
  name: string
  quantity: number | null
  unit: string
  display_quantity: string
  category_key: string | null
  sources: string[]
  in_pantry: boolean
  manual: boolean
  synced_at: string | null
  pending: boolean
}

export interface Shopping {
  week_id: number
  week_start: string
  week_status: WeekStatus
  groups: { category_key: string; label: string; items: ShoppingItem[] }[]
  open_count: number
  pantry_count: number
  pending_count: number
  days_fixed: number
  days_total: number
  last_sync: string | null
  last_sync_error: string
}

export interface RecipeDraft {
  title: string
  description: string
  prep_minutes: number | null
  category_key: string
  price_level: number | null // KI-Schätzung; null = keine
  ingredients: { name: string; quantity: number | null; unit: string; category_key: string }[]
}

/** Die Anfrage wurde auf eine fremde Anmeldeseite umgeleitet (z. B. Pangolin-SSO abgelaufen). */
export class SessionExpiredError extends Error {
  constructor() {
    super('Anmeldung abgelaufen. Bitte neu anmelden.')
  }
}

export const SSO_LOGIN_PATH = '/api/health'

export class ApiError extends Error {
  status: number
  data: Record<string, unknown>
  constructor(status: number, message: string, data: Record<string, unknown>) {
    super(message)
    this.status = status
    this.data = data
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    credentials: 'same-origin',
    redirect: 'manual', // die API leitet nie um; eine Umleitung ist die SSO-Anmeldung davor
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (res.type === 'opaqueredirect') throw new SessionExpiredError()
  if (res.status === 204) return undefined as T
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    let msg = 'Unbekannter Fehler'
    if (typeof data.detail === 'string') msg = data.detail
    else if (Array.isArray(data.detail)) msg = 'Bitte Eingaben prüfen.'
    throw new ApiError(res.status, msg, data)
  }
  return data as T
}

const get = <T>(p: string) => request<T>('GET', p)
const post = <T>(p: string, b: unknown = {}) => request<T>('POST', p, b)
const put = <T>(p: string, b: unknown) => request<T>('PUT', p, b)
const patch = <T>(p: string, b: unknown) => request<T>('PATCH', p, b)
const del = <T>(p: string) => request<T>('DELETE', p)

export const api = {
  meta: () => get<Meta>('/meta'),
  setup: (users: (Omit<User, 'id'> & { pin: string })[], example_recipes: boolean) =>
    post<User[]>('/setup', { users, example_recipes }),
  profiles: () => get<User[]>('/auth/profiles'),
  login: (user_id: number, pin: string) => post<User>('/auth/login', { user_id, pin }),
  logout: () => post<void>('/auth/logout'),
  me: () => get<User>('/auth/me'),

  users: () => get<User[]>('/users'),
  createUser: (u: Omit<User, 'id'> & { pin: string }) => post<User>('/users', u),
  updateUser: (id: number, u: Partial<Omit<User, 'id'>> & { pin?: string }) =>
    patch<User>(`/users/${id}`, u),
  deleteUser: (id: number) => del<void>(`/users/${id}`),

  recipes: (status?: RecipeStatus) =>
    get<RecipeSummary[]>(`/recipes${status ? `?status=${status}` : ''}`),
  recipe: (id: number) => get<Recipe>(`/recipes/${id}`),
  createRecipe: (r: RecipeInput) => post<Recipe>('/recipes', r),
  updateRecipe: (id: number, r: RecipeInput) => put<Recipe>(`/recipes/${id}`, r),
  activateRecipe: (id: number) => post<Recipe>(`/recipes/${id}/activate`),
  archiveRecipe: (id: number) => post<Recipe>(`/recipes/${id}/archive`),
  aiDraft: (wish: string) => post<RecipeDraft>('/recipes/ai-draft', { wish }),
  importUrl: (url: string) => post<RecipeDraft>('/recipes/import-url', { url }),

  week: (start?: string) => get<Week>(`/weeks${start ? `?start=${start}` : ''}`),
  autoDecide: (weekId: number) =>
    post<{ decided: number[]; ties: number[]; empty: number[]; blocked: number[] }>(`/weeks/${weekId}/auto-decide`),
  fixWeek: (weekId: number) => post<{ week: Week; warnings: string[] }>(`/weeks/${weekId}/fix`),
  reopenWeek: (weekId: number) => post<Week>(`/weeks/${weekId}/reopen`),
  setNote: (dayId: number, note: string) => patch<Week>(`/days/${dayId}`, { note }),
  nominate: (dayId: number, recipe_id: number) =>
    post<Week>(`/days/${dayId}/proposals`, { recipe_id }),
  decide: (dayId: number, proposal_id?: number) =>
    post<Week>(`/days/${dayId}/decide`, { proposal_id: proposal_id ?? null }),
  reopenDay: (dayId: number) => post<Week>(`/days/${dayId}/reopen`),
  removeProposal: (id: number) => del<Week>(`/proposals/${id}`),
  vote: (id: number, kind: VoteKind | null) => put<Week>(`/proposals/${id}/vote`, { kind }),
  veto: (id: number, reason: string) => post<Week>(`/proposals/${id}/veto`, { reason }),
  liftVeto: (id: number) => del<Week>(`/proposals/${id}/veto`),

  vendors: () => get<Vendor[]>('/vendors'),
  vendor: (id: number) => get<VendorDetail>(`/vendors/${id}`),
  createVendor: (v: Pick<VendorSummary, 'name' | 'url' | 'phone' | 'delivers' | 'note'>) => post<VendorDetail>('/vendors', v),
  updateVendor: (id: number, v: Partial<Pick<VendorSummary, 'name' | 'url' | 'phone' | 'delivers' | 'note'>>) =>
    patch<VendorDetail>(`/vendors/${id}`, v),
  deleteVendor: (id: number) => del<void>(`/vendors/${id}`),
  importVendor: (url: string) => post<{ vendor: VendorDetail; imported: number }>('/vendors/import', { url }),
  reimportMenu: (id: number, url?: string) =>
    post<{ vendor: VendorDetail; imported: number }>(`/vendors/${id}/menu/import`, url ? { url } : undefined),
  addMenuItem: (id: number, m: { name: string; variant?: string; number?: string; section?: string; price_cents: number | null }) =>
    post<VendorDetail>(`/vendors/${id}/menu`, m),
  deleteMenuItem: (id: number) => del<VendorDetail>(`/menu-items/${id}`),

  makeOrderDay: (dayId: number) => put<Week>(`/days/${dayId}/order`, {}),
  removeOrderDay: (dayId: number) => del<Week>(`/days/${dayId}/order`),
  nominateVendor: (dayId: number, vendor_id: number) => post<Week>(`/days/${dayId}/order/vendors`, { vendor_id }),
  removeVendorProposal: (id: number) => del<Week>(`/order-proposals/${id}`),
  voteVendor: (id: number, kind: VoteKind | null) => put<Week>(`/order-proposals/${id}/vote`, { kind }),
  decideOrder: (dayId: number, proposal_id: number | null, orderer_id: number | null) =>
    post<Week>(`/days/${dayId}/order/decide`, { proposal_id, orderer_id }),
  reopenOrderVoting: (dayId: number) => post<Week>(`/days/${dayId}/order/reopen-voting`),
  setOrderer: (dayId: number, orderer_id: number | null) => put<Week>(`/days/${dayId}/order/orderer`, { orderer_id }),
  placeOrder: (dayId: number) => post<Week>(`/days/${dayId}/order/place`),
  reopenOrder: (dayId: number) => post<Week>(`/days/${dayId}/order/reopen`),
  addOrderItem: (
    dayId: number,
    i: { menu_item_id?: number; name?: string; price_cents?: number | null; quantity?: number; note?: string; for_user_id?: number },
  ) => post<Week>(`/days/${dayId}/order/items`, i),
  patchOrderItem: (id: number, p: { quantity?: number; note?: string }) => patch<Week>(`/order-items/${id}`, p),
  deleteOrderItem: (id: number) => del<Week>(`/order-items/${id}`),

  shopping: (weekId: number) => get<Shopping>(`/weeks/${weekId}/shopping`),
  rebuildShopping: (weekId: number) => post<Shopping>(`/weeks/${weekId}/shopping/rebuild`),
  addItem: (weekId: number, item: Omit<Ingredient, 'id'>) =>
    post<Shopping>(`/weeks/${weekId}/shopping`, item),
  patchItem: (id: number, p: Partial<ShoppingItem>) => patch<Shopping>(`/shopping/${id}`, p),
  deleteItem: (id: number) => del<Shopping>(`/shopping/${id}`),
  sendToBring: (weekId: number) =>
    post<{ sent: number; list_name: string }>(`/weeks/${weekId}/shopping/bring`),
}
