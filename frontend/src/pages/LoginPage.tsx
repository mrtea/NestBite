import { useEffect, useState } from 'react'
import { api, type User } from '../api'
import { Avatar, Button, PinPad, Spinner, useAction } from '../components/ui'
import { useApp } from '../state'

/** Profil antippen, PIN eingeben. Die Session bleibt 90 Tage bestehen. */
export default function LoginPage() {
  const { setUser } = useApp()
  const [profiles, setProfiles] = useState<User[] | null>(null)
  const [selected, setSelected] = useState<User | null>(null)
  const [run, busy] = useAction()

  useEffect(() => {
    api.profiles().then(setProfiles).catch(() => setProfiles([]))
  }, [])

  const login = async (pin: string) => {
    if (!selected) return
    const user = await run(() => api.login(selected.id, pin))
    if (user) setUser(user)
  }

  if (!profiles) return <Spinner />

  return (
    <div className="mx-auto flex min-h-dvh max-w-md flex-col px-6 pt-[max(env(safe-area-inset-top),2rem)] pb-8">
      <div className="mb-8 text-center">
        <img src="/logo.svg" alt="" className="mx-auto mb-3 h-16 w-16" />
        <h1 className="text-3xl font-bold">Essensplan</h1>
        <p className="text-stone-600">{selected ? `Hallo ${selected.name}! PIN eingeben:` : 'Wer bist du?'}</p>
      </div>

      {!selected ? (
        <div className="grid grid-cols-2 gap-4">
          {profiles.map((p) => (
            <button
              key={p.id}
              onClick={() => setSelected(p)}
              className="flex flex-col items-center gap-2 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-stone-200 active:bg-stone-100"
            >
              <Avatar user={p} size="lg" />
              <span className="text-lg font-semibold">{p.name}</span>
            </button>
          ))}
        </div>
      ) : (
        <>
          <div className="mb-6 flex justify-center">
            <Avatar user={selected} size="lg" />
          </div>
          <PinPad onSubmit={login} busy={busy} />
          <Button variant="ghost" className="mx-auto mt-6" onClick={() => setSelected(null)}>
            ← Anderes Profil
          </Button>
        </>
      )}
    </div>
  )
}
