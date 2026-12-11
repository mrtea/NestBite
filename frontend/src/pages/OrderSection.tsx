import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router'
import { api, type Day, type MenuItem, type OrderItem, type Vendor, type VendorDetail, type VendorProposal, type VoteKind, type Week } from '../api'
import { Avatar, Badge, Button, Card, Empty, Sheet, Spinner, useToast } from '../components/ui'
import { euro } from '../format'
import { useApp } from '../state'

type Apply = (fn: () => Promise<Week>, msg?: string) => Promise<void>

/** Inhalt eines Bestelltags: Anbieter-Abstimmung, Bestellungen, Sammelübersicht. */
export default function OrderSection({ day, apply, busy }: { day: Day; apply: Apply; busy: boolean }) {
  const order = day.order!
  const { isParent, user, users, userById } = useApp()
  const toast = useToast()
  const [picker, setPicker] = useState(false)
  const [adding, setAdding] = useState(false)
  const [orderer, setOrderer] = useState<number | null>(user?.id ?? null)
  const canManage = isParent || order.orderer_id === user?.id
  const ordererUser = userById(order.orderer_id)

  return (
    <div className="space-y-4">
      {order.status === 'voting' ? (
        <>
          <Card className="bg-sky-50 ring-sky-200">
            <div className="font-semibold">🍕 Heute wird bestellt statt gekocht</div>
            <p className="text-sm text-stone-600">Schlagt Anbieter vor und stimmt ab. Danach trägt jeder seine Bestellung ein.</p>
          </Card>
          <Button className="w-full" disabled={busy} onClick={() => setPicker(true)}>
            + Anbieter vorschlagen
          </Button>
          {order.tie && isParent && (
            <Card className="bg-amber-50 ring-amber-200">
              <b>Patt!</b> Mehrere Anbieter haben gleich viele Punkte. Wähle mit „Nehmen“ einen aus.
            </Card>
          )}
          {order.proposals.map((p) => (
            <VendorCard
              key={p.id}
              p={p}
              busy={busy}
              canRemove={isParent || p.proposed_by === user?.id}
              isParent={isParent}
              onVote={(k) => apply(() => api.voteVendor(p.id, p.my_vote === k ? null : k))}
              onChoose={() => apply(() => api.decideOrder(day.id, p.id, orderer), 'Anbieter gewählt.')}
              onRemove={() => confirm('Vorschlag zurückziehen?') && apply(() => api.removeVendorProposal(p.id))}
            />
          ))}
          {order.proposals.length === 0 && <Empty>Noch kein Anbieter vorgeschlagen.</Empty>}
          {isParent && order.proposals.length > 0 && (
            <Card className="space-y-3">
              <label className="block text-sm font-semibold" htmlFor="orderer">
                Wer bestellt?
              </label>
              <select id="orderer" className="field" value={orderer ?? ''} onChange={(e) => setOrderer(e.target.value ? Number(e.target.value) : null)}>
                <option value="">noch offen</option>
                {users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name}
                  </option>
                ))}
              </select>
              {!order.tie && (
                <Button variant="secondary" className="w-full" disabled={busy} onClick={() => apply(() => api.decideOrder(day.id, null, orderer), 'Abstimmung geschlossen.')}>
                  Abstimmung schließen (Spitzenreiter)
                </Button>
              )}
            </Card>
          )}
        </>
      ) : (
        <>
          <Card className="bg-brand-50 ring-brand-200">
            <div className="text-sm font-semibold text-brand-800">Wir bestellen bei:</div>
            <div className="text-2xl font-bold">{order.vendor?.name}</div>
            <VendorLinks v={order.vendor!} />
            <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-stone-600">
              <span>Besteller:</span>
              {ordererUser ? (
                <span className="inline-flex items-center gap-1 font-semibold">
                  <Avatar user={ordererUser} size="sm" /> {ordererUser.name}
                </span>
              ) : (
                <span>noch offen</span>
              )}
              {isParent && order.status === 'ordering' && (
                <select
                  className="field !w-auto !py-1 text-sm"
                  aria-label="Besteller ändern"
                  value={order.orderer_id ?? ''}
                  onChange={(e) => apply(() => api.setOrderer(day.id, e.target.value ? Number(e.target.value) : null))}
                >
                  <option value="">offen</option>
                  {users.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name}
                    </option>
                  ))}
                </select>
              )}
            </div>
            {order.status === 'placed' && <Badge tone="green">Bestellt</Badge>}
            {isParent && order.status !== 'placed' && (
              <Button variant="secondary" className="mt-3" disabled={busy} onClick={() => confirm('Zurück zur Abstimmung? Eingetragene Bestellungen bleiben erhalten.') && apply(() => api.reopenOrderVoting(day.id))}>
                Anbieter neu abstimmen
              </Button>
            )}
          </Card>

          {order.status === 'ordering' && (
            <Button className="w-full" disabled={busy} onClick={() => setAdding(true)}>
              + Meine Bestellung eintragen
            </Button>
          )}

          <OrderList order={order} editable={order.status === 'ordering'} apply={apply} busy={busy} />

          <Summary day={day} canManage={canManage} apply={apply} busy={busy} onCopied={() => toast('Bestellung kopiert.')} />
        </>
      )}

      <VendorPicker
        open={picker}
        onClose={() => setPicker(false)}
        exclude={order.proposals.map((p) => p.vendor.id)}
        onPick={async (v) => {
          setPicker(false)
          await apply(() => api.nominateVendor(day.id, v.id), `${v.name} vorgeschlagen.`)
        }}
      />
      {order.vendor && (
        <AddItemSheet
          open={adding}
          vendorId={order.vendor.id}
          canManage={canManage}
          onClose={() => setAdding(false)}
          onAdd={async (item) => {
            setAdding(false)
            await apply(() => api.addOrderItem(day.id, item), 'Eingetragen.')
          }}
        />
      )}
    </div>
  )
}

function VendorLinks({ v }: { v: { url: string; phone: string; delivers: boolean; note: string } }) {
  return (
    <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-stone-600">
      <span>{v.delivers ? '🛵 Lieferung' : '🛍 Abholung'}</span>
      {v.phone && (
        <a className="text-brand-700 underline" href={`tel:${v.phone.replace(/[^\d+]/g, '')}`}>
          📞 {v.phone}
        </a>
      )}
      {v.url && (
        <a className="text-brand-700 underline" href={v.url} target="_blank" rel="noreferrer">
          Webseite
        </a>
      )}
      {v.note && <span>{v.note}</span>}
    </div>
  )
}

function VendorCard(props: {
  p: VendorProposal
  busy: boolean
  canRemove: boolean
  isParent: boolean
  onVote: (k: VoteKind) => void
  onChoose: () => void
  onRemove: () => void
}) {
  const { p, busy } = props
  const { userById } = useApp()
  const proposer = userById(p.proposed_by)
  return (
    <Card className={p.is_leader ? 'ring-2 ring-brand-300' : ''}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-lg font-semibold">{p.vendor.name}</div>
          <VendorLinks v={p.vendor} />
          {proposer && <div className="text-sm text-stone-500">von {proposer.name}</div>}
        </div>
        <div className="text-right">
          <div className="text-2xl font-bold">{p.score}</div>
          <div className="text-xs text-stone-500">Punkte</div>
        </div>
      </div>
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
        <Button variant={p.my_vote === 'up' ? 'primary' : 'secondary'} disabled={busy} aria-pressed={p.my_vote === 'up'} onClick={() => props.onVote('up')}>
          👍 {p.ups}
        </Button>
        <Button variant={p.my_vote === 'favorite' ? 'primary' : 'secondary'} disabled={busy} aria-pressed={p.my_vote === 'favorite'} title="Favorit: 2 Punkte, einer pro Tag" onClick={() => props.onVote('favorite')}>
          ⭐ {p.favorites}
        </Button>
        {props.isParent && (
          <Button variant="secondary" disabled={busy} onClick={props.onChoose}>
            Nehmen
          </Button>
        )}
        {props.canRemove && (
          <Button variant="ghost" className="ml-auto text-stone-500" disabled={busy} aria-label="Zurückziehen" onClick={props.onRemove}>
            🗑
          </Button>
        )}
      </div>
    </Card>
  )
}

function VendorPicker(props: { open: boolean; onClose: () => void; exclude: number[]; onPick: (v: Vendor) => void }) {
  const { isParent } = useApp()
  const [vendors, setVendors] = useState<Vendor[] | null>(null)
  const [creating, setCreating] = useState(false)
  const [form, setForm] = useState({ name: '', url: '', phone: '', delivers: false })
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  useEffect(() => {
    if (!props.open) return
    setCreating(false)
    setForm({ name: '', url: '', phone: '', delivers: false })
    api.vendors().then(setVendors).catch(() => setVendors([]))
  }, [props.open])
  const list = (vendors ?? []).filter((v) => !props.exclude.includes(v.id))

  const create = async () => {
    setBusy(true)
    try {
      const v = await api.createVendor({ name: form.name.trim(), url: form.url.trim(), phone: form.phone.trim(), delivers: form.delivers, note: '' })
      props.onPick(v)
    } catch (e) {
      toast(e instanceof Error ? e.message : 'Anbieter konnte nicht angelegt werden.', 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Sheet open={props.open} onClose={props.onClose} title="Anbieter vorschlagen">
      {!vendors ? (
        <Spinner />
      ) : (
        <>
          {isParent &&
            (creating ? (
              <div className="mb-4 space-y-2 rounded-xl bg-stone-50 p-3">
                <input className="field" autoFocus placeholder="Name, z. B. Lieferando Pizzeria Roma" maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                <input className="field" inputMode="url" placeholder="Link zur Webseite/Speisekarte (optional)" value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} />
                <input className="field" inputMode="tel" placeholder="Telefon (optional)" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={form.delivers} onChange={(e) => setForm({ ...form, delivers: e.target.checked })} />
                  Liefert (sonst Abholung)
                </label>
                <div className="flex gap-2">
                  <Button disabled={busy || !form.name.trim()} onClick={create}>
                    Anlegen & vorschlagen
                  </Button>
                  <Button variant="ghost" onClick={() => setCreating(false)}>
                    Abbrechen
                  </Button>
                </div>
              </div>
            ) : (
              <div className="mb-3 space-y-1">
                <Button variant="secondary" className="w-full" onClick={() => setCreating(true)}>
                  + Neuen Anbieter anlegen
                </Button>
                <p className="text-center text-sm text-stone-500">
                  Mit Speisekarte-Import:{' '}
                  <Link to="/anbieter" className="text-brand-700 underline">
                    Anbieter verwalten
                  </Link>
                </p>
              </div>
            ))}
          <ul className="divide-y divide-stone-100">
            {list.map((v) => (
              <li key={v.id}>
                <button className="flex w-full items-center justify-between gap-2 py-3 text-left active:bg-stone-50" onClick={() => props.onPick(v)}>
                  <span className="font-medium">{v.name}</span>
                  <span className="text-sm text-stone-500">{v.menu_count > 0 ? `${v.menu_count} Gerichte` : 'ohne Karte'}</span>
                </button>
              </li>
            ))}
            {list.length === 0 && <Empty>{isParent ? 'Keine weiteren Anbieter in der Liste.' : 'Keine weiteren Anbieter. Mama oder Papa können welche anlegen.'}</Empty>}
          </ul>
        </>
      )}
    </Sheet>
  )
}

function AddItemSheet(props: {
  open: boolean
  vendorId: number
  canManage: boolean
  onClose: () => void
  onAdd: (i: { menu_item_id?: number; name?: string; price_cents?: number | null; quantity: number; note: string; for_user_id?: number }) => void
}) {
  const { users, user } = useApp()
  const [vendor, setVendor] = useState<VendorDetail | null>(null)
  const [q, setQ] = useState('')
  const [picked, setPicked] = useState<MenuItem | null>(null)
  const [free, setFree] = useState(false)
  const [name, setName] = useState('')
  const [priceText, setPriceText] = useState('')
  const [quantity, setQuantity] = useState(1)
  const [note, setNote] = useState('')
  const [forUser, setForUser] = useState<number | undefined>(undefined)

  useEffect(() => {
    if (!props.open) return
    setPicked(null)
    setFree(false)
    setQ('')
    setQuantity(1)
    setNote('')
    setName('')
    setPriceText('')
    setForUser(undefined)
    api.vendor(props.vendorId).then(setVendor).catch(() => setVendor(null))
  }, [props.open, props.vendorId])

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase()
    return (vendor?.menu ?? []).filter((m) => !needle || `${m.number} ${m.name} ${m.description} ${m.section}`.toLowerCase().includes(needle))
  }, [vendor, q])

  const sections = useMemo(() => {
    const groups: { section: string; items: MenuItem[] }[] = []
    for (const m of filtered) {
      const g = groups.find((x) => x.section === m.section)
      if (g) g.items.push(m)
      else groups.push({ section: m.section, items: [m] })
    }
    return groups
  }, [filtered])

  const parsePrice = (): number | null => {
    const t = priceText.trim().replace(',', '.')
    if (!t) return null
    const n = Number(t)
    return Number.isFinite(n) && n >= 0 ? Math.round(n * 100) : null
  }
  const submit = () => {
    const base = { quantity, note, for_user_id: forUser }
    if (picked) props.onAdd({ ...base, menu_item_id: picked.id })
    else props.onAdd({ ...base, name: name.trim(), price_cents: parsePrice() })
  }

  const form = picked || free
  return (
    <Sheet open={props.open} onClose={props.onClose} title={picked ? picked.label : free ? 'Eigener Eintrag' : 'Was möchtest du?'}>
      {!form ? (
        !vendor ? (
          <Spinner />
        ) : (
          <>
            <input className="field mb-3" placeholder="Suchen (Name oder Nummer) …" value={q} onChange={(e) => setQ(e.target.value)} />
            <Button variant="secondary" className="mb-3 w-full" onClick={() => setFree(true)}>
              ✏️ Etwas anderes eintragen
            </Button>
            {sections.map((g) => (
              <div key={g.section} className="mb-2">
                {g.section && <div className="sticky top-0 bg-white py-1 text-sm font-bold text-stone-500">{g.section}</div>}
                <ul className="divide-y divide-stone-100">
                  {g.items.map((m) => (
                    <li key={m.id}>
                      <button className="flex w-full items-start justify-between gap-2 py-2.5 text-left active:bg-stone-50" onClick={() => setPicked(m)}>
                        <span className="min-w-0">
                          <span className="font-medium">{m.label}</span>
                          {m.description && <span className="block truncate text-sm text-stone-500">{m.description}</span>}
                        </span>
                        <span className="shrink-0 text-sm text-stone-600">{euro(m.price_cents)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            {sections.length === 0 && <Empty>{vendor.menu.length ? 'Nichts gefunden.' : 'Für diesen Anbieter gibt es keine Karte. Trag dein Gericht von Hand ein.'}</Empty>}
          </>
        )
      ) : (
        <div className="space-y-3">
          {picked ? (
            <p className="text-stone-600">
              {picked.description} <b>{euro(picked.price_cents)}</b>
            </p>
          ) : (
            <>
              <input className="field" placeholder="Gericht" value={name} maxLength={160} onChange={(e) => setName(e.target.value)} />
              <input className="field" placeholder="Preis in € (optional)" inputMode="decimal" value={priceText} onChange={(e) => setPriceText(e.target.value)} />
            </>
          )}
          <div className="flex items-center gap-3">
            <span className="font-semibold">Anzahl</span>
            <Button variant="secondary" aria-label="Weniger" disabled={quantity <= 1} onClick={() => setQuantity(quantity - 1)}>
              −
            </Button>
            <span className="w-6 text-center text-lg font-bold">{quantity}</span>
            <Button variant="secondary" aria-label="Mehr" disabled={quantity >= 50} onClick={() => setQuantity(quantity + 1)}>
              +
            </Button>
          </div>
          <input className="field" placeholder="Anmerkung, z. B. ohne Zwiebeln" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} />
          {props.canManage && (
            <select className="field" aria-label="Für wen" value={forUser ?? ''} onChange={(e) => setForUser(e.target.value ? Number(e.target.value) : undefined)}>
              <option value="">für mich ({user?.name})</option>
              {users
                .filter((u) => u.id !== user?.id)
                .map((u) => (
                  <option key={u.id} value={u.id}>
                    für {u.name}
                  </option>
                ))}
            </select>
          )}
          <div className="flex gap-2">
            <Button disabled={!picked && !name.trim()} onClick={submit}>
              Hinzufügen
            </Button>
            <Button variant="ghost" onClick={() => (picked ? setPicked(null) : setFree(false))}>
              Zurück
            </Button>
          </div>
        </div>
      )}
    </Sheet>
  )
}

function OrderList({ order, editable, apply, busy }: { order: NonNullable<Day['order']>; editable: boolean; apply: Apply; busy: boolean }) {
  const { user, isParent, userById } = useApp()
  const canManage = isParent || order.orderer_id === user?.id
  const byUser = new Map<number, OrderItem[]>()
  for (const i of order.items) byUser.set(i.user_id, [...(byUser.get(i.user_id) ?? []), i])
  if (byUser.size === 0) return <Empty>Noch keine Bestellungen.</Empty>
  return (
    <div className="space-y-3">
      {[...byUser.entries()].map(([uid, items]) => {
        const u = userById(uid)
        const mine = uid === user?.id || canManage
        return (
          <Card key={uid}>
            <div className="mb-2 flex items-center gap-2 font-semibold">
              {u && <Avatar user={u} size="sm" />} {u?.name ?? 'Unbekannt'}
              <span className="ml-auto text-sm font-normal text-stone-500">{euro(items.some((i) => i.price_cents != null) ? items.reduce((s, i) => s + (i.price_cents ?? 0) * i.quantity, 0) : null)}</span>
            </div>
            <ul className="divide-y divide-stone-100">
              {items.map((i) => (
                <li key={i.id} className="flex items-center gap-2 py-2">
                  <div className="min-w-0 flex-1">
                    <div>
                      <b>{i.quantity}×</b> {i.name}
                    </div>
                    {i.note && <div className="text-sm text-stone-500">{i.note}</div>}
                  </div>
                  <span className="text-sm text-stone-600">{euro(i.price_cents == null ? null : i.price_cents * i.quantity)}</span>
                  {editable && mine && (
                    <>
                      <Button variant="ghost" aria-label="Weniger" disabled={busy || i.quantity <= 1} onClick={() => apply(() => api.patchOrderItem(i.id, { quantity: i.quantity - 1 }))}>
                        −
                      </Button>
                      <Button variant="ghost" aria-label="Mehr" disabled={busy || i.quantity >= 50} onClick={() => apply(() => api.patchOrderItem(i.id, { quantity: i.quantity + 1 }))}>
                        +
                      </Button>
                      <Button variant="ghost" className="text-stone-500" aria-label="Entfernen" disabled={busy} onClick={() => apply(() => api.deleteOrderItem(i.id))}>
                        🗑
                      </Button>
                    </>
                  )}
                </li>
              ))}
            </ul>
          </Card>
        )
      })}
    </div>
  )
}

function Summary({ day, canManage, apply, busy, onCopied }: { day: Day; canManage: boolean; apply: Apply; busy: boolean; onCopied: () => void }) {
  const order = day.order!
  const toast = useToast()
  if (order.summary.count === 0) return null
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(order.summary.text)
      onCopied()
    } catch {
      toast('Kopieren nicht möglich. Bitte den Text markieren.', 'error')
    }
  }
  return (
    <Card className="space-y-3">
      <h2 className="font-bold">Sammelbestellung ({order.summary.count} Stück)</h2>
      <ul className="space-y-1">
        {order.summary.lines.map((l, idx) => (
          <li key={idx} className="flex justify-between gap-3">
            <span>
              <b>{l.quantity}×</b> {l.name}
              {l.note && <span className="text-stone-500"> ({l.note})</span>}
            </span>
            <span className="shrink-0 text-stone-600">{euro(l.total_cents)}</span>
          </li>
        ))}
      </ul>
      {order.summary.total_cents != null && (
        <div className="flex justify-between border-t border-stone-200 pt-2 font-bold">
          <span>Summe</span>
          <span>{euro(order.summary.total_cents)}</span>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={copy}>
          📋 Kopieren
        </Button>
        {canManage && order.status === 'ordering' && (
          <Button disabled={busy} onClick={() => confirm('Bestellung abschließen? Danach können keine Positionen mehr geändert werden.') && apply(() => api.placeOrder(day.id), 'Als bestellt markiert.')}>
            ✅ Bestellt
          </Button>
        )}
        {canManage && order.status === 'placed' && (
          <Button variant="secondary" disabled={busy} onClick={() => apply(() => api.reopenOrder(day.id))}>
            Bestellung wieder öffnen
          </Button>
        )}
      </div>
    </Card>
  )
}
