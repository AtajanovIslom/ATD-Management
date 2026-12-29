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

/**
 * "Vazifalar" sahifasidagi yil: vazifalar yaratilgan yili bo'yicha chiqadi.
 * Tanlov manzilda (`?year=2026`); berilmasa — joriy yil.
 */
export default function useTaskYear() {
  const [params, setParams] = useSearchParams()
  const years = taskYears()
  const value = params.get('year')
  const year = value === ALL_YEARS || years.includes(value) ? value : years[0]
  const setYear = (next) => setParams(prev => {
    const p = new URLSearchParams(prev)
    p.set('year', next)
    return p
  }, { replace: true })
  return { year, years, setYear }
}
