import { useSearchParams } from 'react-router-dom'

/**
 * Yaratish formasi ro'yxat sahifasi ichida ochiladi (`?new=1`) — shuning uchun
 * unga havola berish mumkin va brauzerning "orqaga" tugmasi formani yopadi.
 */
export default function useCreateForm(allowed) {
  const [params, setParams] = useSearchParams()
  const toggle = (show) => setParams(prev => {
    const p = new URLSearchParams(prev)
    if (show) p.set('new', '1')
    else p.delete('new')
    return p
  }, { replace: !show })
  return {
    open: allowed && params.get('new') === '1',
    show: () => toggle(true),
    hide: () => toggle(false),
  }
}
