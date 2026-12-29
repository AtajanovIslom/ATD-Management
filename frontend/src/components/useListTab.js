import { useSearchParams } from 'react-router-dom'

/**
 * Ro'yxat oynasi manzilda turadi (`/tasks?tab=overdue`): asosiy sahifadagi
 * sonlar to'g'ridan-to'g'ri kerakli oynani ochadi, tafsilotdan "Orqaga"
 * qaytilganda ham o'sha oyna qoladi.
 */
export default function useListTab(tabs, fallback = 'active') {
  const [params, setParams] = useSearchParams()
  const value = params.get('tab')
  const setTab = (next) => setParams(prev => {
    const p = new URLSearchParams(prev)
    p.set('tab', next)
    return p
  }, { replace: true })
  return [tabs.includes(value) ? value : fallback, setTab]
}
