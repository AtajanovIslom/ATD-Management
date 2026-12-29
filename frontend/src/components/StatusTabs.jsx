/**
 * Holat oynalari (Faol / Tugallangan / Bekor qilingan / Nofaol).
 * `tabs` — [{ value, label, count, danger }] ko'rinishida (`danger` — soni qizil).
 */
export default function StatusTabs({ tabs, value, onChange }) {
  return (
    <div className="status-tabs">
      {tabs.map(tab => {
        const active = tab.value === value
        return (
          <button key={tab.value} type="button"
            onClick={() => onChange(tab.value)}
            className={`status-tab ${active ? 'status-tab-active' : ''}`}>
            {tab.label}
            {tab.count != null && (
              <span className={`status-tab-count ${tab.danger ? 'status-tab-count--danger' : ''}`}>{tab.count}</span>
            )}
          </button>
        )
      })}
    </div>
  )
}
