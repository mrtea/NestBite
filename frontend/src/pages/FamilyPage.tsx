import { useState } from 'react'
import { api, type Role, type User } from '../api'
import { Avatar, Badge, Button, Card, PageHeader, Sheet, useAction } from '../components/ui'
import { AVATAR_COLORS } from '../format'
import { useApp } from '../state'

export default function FamilyPage() {
  const { user, users, isParent, reloadUsers, setUser, meta } = useApp()
  const [run, busy] = useAction()
  const [editing, setEditing] = useState<User | 'new' | null>(null)

  const logout = async () => {
    await run(() => api.logout())
    setUser(null)
  }

  return (
    <>
      <PageHeader title="Familie" />

      <div className="space-y-2">
        {users.map((u) => (
          <Card key={u.id} className="flex items-center gap-3 py-3">
            <Avatar user={u} />
            <div className="flex-1">
              <div className="font-semibold">
                {u.name} {u.id === user?.id && <span className="text-sm text-stone-500">(du)</span>}
              </div>
              <Badge tone={u.role === 'parent' ? 'green' : 'blue'}>{u.role === 'parent' ? 'Elternteil' : 'Kind'}</Badge>
            </div>
            {(isParent || u.id === user?.id) && (
              <Button variant="ghost" onClick={() => setEditing(u)}>
                {isParent ? 'Bearbeiten' : 'PIN ändern'}
              </Button>
            )}
          </Card>
        ))}
      </div>

      {isParent && (
        <Button variant="secondary" className="mt-3 w-full" onClick={() => setEditing('new')}>
          + Person hinzufügen
        </Button>
      )}

      <Card className="mt-6 space-y-1 text-sm text-stone-600">
        <div>KI-Zutatenvorschläge: {meta?.ai_enabled ? '✅ aktiv' : '– nicht eingerichtet'}</div>
        <div>Bring!: {meta?.bring_enabled ? `✅ Liste „${meta.bring_list_name}“` : '– nicht eingerichtet'}</div>
      </Card>

      <Button variant="secondary" className="mt-6 w-full" disabled={busy} onClick={logout}>
        Abmelden
      </Button>

      {editing && (
        <EditSheet
          target={editing}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            setEditing(null)
            await reloadUsers()
          }}
        />
      )}
    </>
  )
}

function EditSheet({ target, onClose, onSaved }: { target: User | 'new'; onClose: () => void; onSaved: () => void }) {
  const { isParent, user } = useApp()
  const isNew = target === 'new'
  const [name, setName] = useState(isNew ? '' : target.name)
  const [role, setRole] = useState<Role>(isNew ? 'child' : target.role)
  const [color, setColor] = useState(isNew ? AVATAR_COLORS[4] : target.color)
  const [pin, setPin] = useState('')
  const [run, busy] = useAction()

  const save = async () => {
    if (pin && !/^\d{4}$/.test(pin)) return
    const ok = isNew
      ? await run(() => api.createUser({ name, role, color, pin }), 'Person angelegt.')
      : await run(
          () => api.updateUser(target.id, isParent ? { name, role, color, ...(pin ? { pin } : {}) } : { pin }),
          pin ? 'Gespeichert. Diese Person muss sich neu anmelden.' : 'Gespeichert.',
        )
    if (ok) onSaved()
  }

  const remove = async () => {
    if (isNew || !confirm(`${target.name} wirklich entfernen? Stimmen dieser Person werden gelöscht.`)) return
    const ok = await run(() => api.deleteUser(target.id).then(() => true), 'Entfernt.')
    if (ok) onSaved()
  }

  const valid = isNew ? name.trim() && /^\d{4}$/.test(pin) : !pin || /^\d{4}$/.test(pin)

  return (
    <Sheet open onClose={onClose} title={isNew ? 'Neue Person' : target.name}>
      <div className="space-y-3">
        {isParent && (
          <>
            <input className="field" placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} />
            <select className="field" value={role} onChange={(e) => setRole(e.target.value as Role)}>
              <option value="parent">Elternteil</option>
              <option value="child">Kind</option>
            </select>
            <div className="flex gap-2">
              {AVATAR_COLORS.map((c) => (
                <button
                  key={c}
                  type="button"
                  aria-label={`Farbe ${c}`}
                  onClick={() => setColor(c)}
                  className={`h-8 w-8 rounded-full ${color === c ? 'ring-2 ring-stone-900 ring-offset-2' : ''}`}
                  style={{ backgroundColor: c }}
                />
              ))}
            </div>
          </>
        )}
        <input
          className="field"
          inputMode="numeric"
          maxLength={4}
          placeholder={isNew ? 'PIN (4 Ziffern)' : 'Neue PIN (leer = unverändert)'}
          value={pin}
          onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))}
        />
        <Button className="w-full" disabled={!valid || busy} onClick={save}>
          Speichern
        </Button>
        {isParent && !isNew && target.id !== user?.id && (
          <Button variant="ghost" className="w-full text-red-700" disabled={busy} onClick={remove}>
            Person entfernen
          </Button>
        )}
      </div>
    </Sheet>
  )
}
