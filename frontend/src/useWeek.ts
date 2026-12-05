import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router'
import { api, type Week } from './api'
import { useApp } from './state'

/** Lädt die Woche aus ?woche=YYYY-MM-DD (Standard: die Folgewoche). */
export function useWeek() {
  const { meta } = useApp()
  const [params, setParams] = useSearchParams()
  const start = params.get('woche') ?? meta?.next_week_start ?? undefined
  const [week, setWeek] = useState<Week | null>(null)
  const [error, setError] = useState(false)

  const reload = useCallback(async () => {
    try {
      setWeek(await api.week(start))
      setError(false)
    } catch {
      setError(true)
    }
  }, [start])

  useEffect(() => {
    reload()
  }, [reload])

  const goTo = (s: string) => setParams(s === meta?.next_week_start ? {} : { woche: s })

  return { week, setWeek, reload, error, start, goTo }
}
