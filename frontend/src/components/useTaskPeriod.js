import { useSearchParams } from 'react-router-dom'

// Tizimda vazifalar shu yildan yuritiladi
const FIRST_YEAR = 2026

export const ALL_YEARS = 'all'

/** 2026 dan joriy yilgacha, yangisi birinchi — har yangi yilda o'zi uzayadi. */
export function taskYears(now = new Date()) {
  const years = []
  for (let y = Math.max(FIRST_YEAR, now.getFullYear()); y >= FIRST_YEAR; y--) years.push(String(y))
  return years
}

/** Yildan mustaqil davrlar; oylar esa '1'..'12' */
export const RECENT = ['today', 'week']
const MONTHS = Array.from({ length: 12 }, (_, i) => String(i + 1))

/**
 * "Vazifalar" sahifasidagi davr: vazifalar yaratilgan sanasi bo'yicha chiqadi.
 * Tanlov manzilda (`?year=2026&period=12`); berilmasa — butun joriy yil.
 */
export default function useTaskPeriod() {
  const [params, setParams] = useSearchParams()
  const years = taskYears()
  const y = params.get('year')
  const year = y === ALL_YEARS || years.includes(y) ? y : years[0]
  const p = params.get('period')
  const isMonth = MONTHS.includes(p)
  // Oy aniq yilniki — "Barcha yillar" bilan birga ma'nosi yo'q
  const period = RECENT.includes(p) || (isMonth && year !== ALL_YEARS) ? p : ''

  const update = (next) => setParams(prev => {
    const q = new URLSearchParams(prev)
    for (const [k, v] of Object.entries(next)) {
      if (v) q.set(k, v)
      else q.delete(k)
    }
    return q
  }, { replace: true })

  return {
    year, years, period,
    // API so'rovlari uchun tayyor qism
    query: new URLSearchParams({ year, ...(period && { period }) }).toString(),
    setYear: (next) => update({ year: next, ...(next === ALL_YEARS && isMonth && { period: '' }) }),
    // "Barcha yillar"da oy tanlansa — joriy yilning shu oyi
    setPeriod: (next) => update({
      period: next,
      ...(MONTHS.includes(next) && year === ALL_YEARS && { year: years[0] }),
    }),
  }
}
