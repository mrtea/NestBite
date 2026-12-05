import { useState } from 'react'
import { api, type Role } from '../api'
import { Avatar, Button, Card, useAction } from '../components/ui'
import { AVATAR_COLORS } from '../format'
import { useApp } from '../state'

interface Row {
  name: string
  role: Role
  pin: string
  color: string
}

const START: Row[] = [
  { name: '', role: 'parent', pin: '', color: AVATAR_COLORS[0] },
  { name: '', role: 'parent', pin: '', color: AVATAR_COLORS[1] },
  { name: '', role: 'child', pin: '', color: AVATAR_COLORS[2] },
  { name: '', role: 'child', pin: '', color: AVATAR_COLORS[3] },
]

/** Ersteinrichtung: Familienmitglieder mit PIN anlegen (nur solange niemand existiert). */
export default function SetupPage() {
  const { refresh } = useApp()
  const [rows, setRows] = useState<Row[]>(START)
  const [examples, setExamples] = useState(true)
  const [run, busy] = useAction()

  const update = (i: number, patch: Partial<Row>) =>
    setRows(rows.map((r, j) => (i === j ? { ...r, ...patch } : r)))

  const filled = rows.filter((r) => r.name.trim())
  const valid =
    filled.length > 0 &&
    filled.some((r) => r.role === 'parent') &&
    filled.every((r) => /^\d{4}$/.test(r.pin))

  const submit = async () => {
    const ok = await run(() => api.setup(filled, examples), 'Familie angelegt. Jetzt anmelden!')
    if (ok) await refresh()
  }

  return (
    <div className="mx-auto max-w-lg px-4 pt-[max(env(safe-area-inset-top),1.5rem)] pb-10">
      <h1 className="mb-1 text-3xl font-bold">Willkommen! 👋</h1>
      <p className="mb-6 text-stone-600">
        Lege einmalig eure Familie an. Jede Person bekommt eine 4-stellige PIN zum Anmelden.
      </p>
      <div className="space-y-3">
        {rows.map((r, i) => (
          <Card key={i} className="space-y-3">
            <div className="flex items-center gap-3">
              <Avatar user={{ name: r.name || '?', color: r.color }} />
              <input
                className="field"
                placeholder={r.role === 'parent' ? 'Name (Elternteil)' : 'Name (Kind)'}
                value={r.name}
                onChange={(e) => update(i, { name: e.target.value })}
              />
            </div>
            <div className="flex gap-2">
              <select className="field" value={r.role} onChange={(e) => update(i, { role: e.target.value as Role })}>
                <option value="parent">Elternteil</option>
                <option value="child">Kind</option>
              </select>
              <input
                className="field"
                inputMode="numeric"
                pattern="\d*"
                maxLength={4}
                placeholder="PIN (4 Ziffern)"
                value={r.pin}
                onChange={(e) => update(i, { pin: e.target.value.replace(/\D/g, '') })}
              />
            </div>
            <div className="flex gap-2">
              {AVATAR_COLORS.map((c) => (
                <button
                  key={c}
                  type="button"
                  aria-label={`Farbe ${c}`}
                  onClick={() => update(i, { color: c })}
                  className={`h-7 w-7 rounded-full ${r.color === c ? 'ring-2 ring-stone-900 ring-offset-2' : ''}`}
                  style={{ backgroundColor: c }}
                />
              ))}
            </div>
          </Card>
        ))}
      </div>
      <Button variant="ghost" className="mt-2" onClick={() => setRows([...rows, { name: '', role: 'child', pin: '', color: AVATAR_COLORS[rows.length % AVATAR_COLORS.length] }])}>
        + Person hinzufügen
      </Button>
      <label className="my-4 flex items-center gap-3 text-stone-700">
        <input type="checkbox" className="h-5 w-5 accent-brand-600" checked={examples} onChange={(e) => setExamples(e.target.checked)} />
        Drei Beispielrezepte anlegen
      </label>
      <Button className="w-full" disabled={!valid || busy} onClick={submit}>
        Einrichten
      </Button>
      {!valid && (
        <p className="mt-2 text-center text-sm text-stone-500">
          Mindestens ein Elternteil, jede Person mit 4-stelliger PIN.
        </p>
      )}
    </div>
  )
}
