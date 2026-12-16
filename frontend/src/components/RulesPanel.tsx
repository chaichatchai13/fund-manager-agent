import React, { useEffect, useState } from 'react'
import type { SellPutRule } from '../types'
import { MonitorsSection } from './MonitorCards'

type RuleFilter = 'all' | 'manual' | 'drop_monitor' | 'call_monitor'

const FILTERS: { id: RuleFilter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'manual', label: 'My rules' },
  { id: 'drop_monitor', label: '📉 Put monitor' },
  { id: 'call_monitor', label: '📈 Call monitor' },
]

const SOURCE_BADGE: Record<string, { label: string; color: string; bg: string }> = {
  drop_monitor: { label: 'PUT MONITOR', color: '#f0883e', bg: '#2d1d0e' },
  call_monitor: { label: 'CALL MONITOR', color: '#a371f7', bg: '#231a3a' },
}

const CARD: React.CSSProperties = {
  background: '#161b22',
  border: '1px solid #30363d',
  borderRadius: 12,
  overflow: 'hidden',
}

function useIsMobile(bp = 768) {
  const [m, setM] = useState(() => window.innerWidth < bp)
  useEffect(() => {
    const h = () => setM(window.innerWidth < bp)
    window.addEventListener('resize', h)
    return () => window.removeEventListener('resize', h)
  }, [bp])
  return m
}

export function RulesPanel() {
  const [rules, setRules] = useState<SellPutRule[]>([])
  const [loading, setLoading] = useState(true)
  const [editingRule, setEditingRule] = useState<SellPutRule | null>(null)
  const [filter, setFilter] = useState<RuleFilter>('all')
  const isMobile = useIsMobile()

  const fetchRules = async () => {
    const res = await fetch('/api/rules')
    setRules(await res.json())
    setLoading(false)
  }

  useEffect(() => { fetchRules() }, [])

  const toggleRule = async (rule: SellPutRule) => {
    await fetch(`/api/rules/${rule.id}/toggle`, { method: 'PATCH' })
    fetchRules()
  }

  const deleteRule = async (ruleId: string) => {
    if (!confirm('Delete this rule?')) return
    await fetch(`/api/rules/${ruleId}`, { method: 'DELETE' })
    fetchRules()
  }

  const retryRule = async (rule: SellPutRule) => {
    if (!rule.enabled) {
      alert('Rule is paused — enable it first, then retry.')
      return
    }
    // Clear error optimistically so the banner disappears immediately
    setRules((prev) => prev.map((r) => r.id === rule.id ? { ...r, last_error: null, last_error_at: null } : r))
    await fetch(`/api/rules/${rule.id}/retry`, { method: 'POST' })
    // Refresh after a short delay so any new error from the scan is reflected
    setTimeout(fetchRules, 5000)
  }

  const counts: Record<RuleFilter, number> = {
    all: rules.length,
    manual: rules.filter((r) => (r.source ?? 'manual') === 'manual').length,
    drop_monitor: rules.filter((r) => r.source === 'drop_monitor').length,
    call_monitor: rules.filter((r) => r.source === 'call_monitor').length,
  }
  const visible = filter === 'all' ? rules : rules.filter((r) => (r.source ?? 'manual') === filter)

  return (
    <>
    <MonitorsSection onRulesChanged={fetchRules} />
    <div style={CARD}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '14px 20px', borderBottom: '1px solid #30363d', gap: 12, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <h2 style={{ color: '#e6edf3', fontWeight: 600, fontSize: 15, margin: 0 }}>Trading Rules</h2>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {FILTERS.map((f) => (
              <button key={f.id} onClick={() => setFilter(f.id)} style={{
                background: filter === f.id ? '#1f6feb22' : 'transparent',
                border: `1px solid ${filter === f.id ? '#1f6feb' : '#30363d'}`,
                color: filter === f.id ? '#58a6ff' : '#8b949e',
                borderRadius: 14, padding: '3px 10px', fontSize: 12, cursor: 'pointer', fontFamily: 'inherit',
              }}>
                {f.label} ({counts[f.id]})
              </button>
            ))}
          </div>
        </div>
      </div>

      {loading && (
        <div style={{ padding: '32px 20px', textAlign: 'center', color: '#484f58', fontSize: 13 }}>
          Loading rules…
        </div>
      )}

      {!loading && rules.length === 0 && (
        <div style={{ padding: '32px 20px', textAlign: 'center', color: '#484f58', fontSize: 13 }}>
          No rules yet. Turn on the Put Monitor or Call Monitor above — they create rules for you.
        </div>
      )}

      {!loading && rules.length > 0 && visible.length === 0 && (
        <div style={{ padding: '32px 20px', textAlign: 'center', color: '#484f58', fontSize: 13 }}>
          No rules in this view yet.
        </div>
      )}

      {!loading && visible.length > 0 && (
        <div>
          {visible.map((rule, idx) => (
            <RuleRow
              key={rule.id}
              rule={rule}
              isLast={idx === visible.length - 1}
              onToggle={() => toggleRule(rule)}
              onEdit={() => setEditingRule(rule)}
              onDelete={() => deleteRule(rule.id)}
              onRetry={() => retryRule(rule)}
            />
          ))}
        </div>
      )}

      {/* Edit modal */}
      {editingRule && (
        <RuleFormModal
          isMobile={isMobile}
          existingRule={editingRule}
          onSaved={() => { setEditingRule(null); fetchRules() }}
          onCancel={() => setEditingRule(null)}
        />
      )}
    </div>
    </>
  )
}

function RuleRow({
  rule,
  isLast,
  onToggle,
  onEdit,
  onDelete,
  onRetry,
}: {
  rule: SellPutRule
  isLast: boolean
  onToggle: () => void
  onEdit: () => void
  onDelete: () => void
  onRetry: () => void
}) {
  const isCoveredCall = rule.strategy_type === 'SELL_COVERED_CALL'

  return (
    <div
      style={{
        display: 'flex',
        alignItems: 'flex-start',
        justifyContent: 'space-between',
        padding: '14px 20px',
        borderBottom: isLast ? 'none' : '1px solid #21262d',
        transition: 'background 0.1s',
      }}
      onMouseEnter={(e) => (e.currentTarget.style.background = '#1c2128')}
      onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}
    >
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 14 }}>
        {/* Toggle */}
        <button
          onClick={onToggle}
          style={{
            marginTop: 3, width: 36, height: 20, borderRadius: 10,
            background: rule.enabled ? '#3fb950' : '#30363d',
            border: 'none', cursor: 'pointer', position: 'relative',
            transition: 'background 0.2s', flexShrink: 0,
          }}
        >
          <span style={{
            position: 'absolute', top: 3, left: rule.enabled ? 19 : 3,
            width: 14, height: 14, borderRadius: '50%', background: '#fff',
            transition: 'left 0.2s',
          }} />
        </button>

        {/* Content */}
        <div>
          <div style={{ color: '#e6edf3', fontWeight: 600, fontSize: 14, display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
            {rule.name}
            {isCoveredCall ? (
              <span style={{ background: '#1f2d45', color: '#58a6ff', fontSize: 10, padding: '1px 6px', borderRadius: 4, fontWeight: 600, letterSpacing: '0.02em' }}>
                CALL
              </span>
            ) : (
              <span style={{ background: '#1a3028', color: '#3fb950', fontSize: 10, padding: '1px 6px', borderRadius: 4, fontWeight: 600, letterSpacing: '0.02em' }}>
                PUT
              </span>
            )}
            {rule.source && SOURCE_BADGE[rule.source] && (
              <span title="Created by a monitor — switches itself off after placing its order" style={{
                background: SOURCE_BADGE[rule.source].bg, color: SOURCE_BADGE[rule.source].color,
                fontSize: 10, padding: '1px 6px', borderRadius: 4, fontWeight: 600, letterSpacing: '0.02em',
              }}>
                {SOURCE_BADGE[rule.source].label}
              </span>
            )}
            {!rule.enabled && (
              <span style={{ background: '#21262d', color: '#8b949e', fontSize: 10, padding: '1px 6px', borderRadius: 4, fontWeight: 500 }}>
                PAUSED
              </span>
            )}
          </div>

          {/* Symbol tags */}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 6 }}>
            {rule.symbols
              .sort((a, b) => a.priority - b.priority)
              .map((s) => (
                <span key={s.symbol} style={{
                  background: '#1f2937', color: '#58a6ff', border: '1px solid #1f6feb44',
                  borderRadius: 4, padding: '1px 7px', fontSize: 11, fontWeight: 600,
                }}>
                  {s.symbol}
                </span>
              ))}
          </div>

          {/* Order error banner — shown when last placement attempt failed */}
          {rule.last_error && (
            <div style={{
              marginTop: 8,
              padding: '8px 10px',
              background: '#2d1b1b',
              border: '1px solid #6e3030',
              borderRadius: 6,
              display: 'flex',
              alignItems: 'flex-start',
              justifyContent: 'space-between',
              gap: 8,
            }}>
              <div style={{ display: 'flex', alignItems: 'flex-start', gap: 6 }}>
                <span style={{ color: '#f85149', fontSize: 13, flexShrink: 0 }}>⚠️</span>
                <div>
                  <span style={{ color: '#f85149', fontSize: 11, fontWeight: 600 }}>Order failed: </span>
                  <span style={{ color: '#ffa198', fontSize: 11 }}>{rule.last_error}</span>
                  {rule.last_error_at && (
                    <span style={{ color: '#484f58', fontSize: 10, marginLeft: 8 }}>
                      {new Date(rule.last_error_at).toLocaleString()}
                    </span>
                  )}
                </div>
              </div>
              <button
                onClick={(e) => { e.stopPropagation(); onRetry() }}
                style={{
                  flexShrink: 0,
                  padding: '3px 10px',
                  fontSize: 11,
                  fontWeight: 600,
                  background: '#1f6feb',
                  color: '#fff',
                  border: 'none',
                  borderRadius: 5,
                  cursor: 'pointer',
                  fontFamily: 'inherit',
                  whiteSpace: 'nowrap',
                }}
                onMouseEnter={(e) => (e.currentTarget.style.background = '#388bfd')}
                onMouseLeave={(e) => (e.currentTarget.style.background = '#1f6feb')}
              >
                ↻ Retry Now
              </button>
            </div>
          )}

          {/* Scan note — shows why the rule did/didn't fire last scan */}
          {rule.last_scan_note && !rule.last_error && (
            <div style={{ marginTop: 6, display: 'flex', alignItems: 'flex-start', gap: 5 }}>
              <span style={{ fontSize: 11, flexShrink: 0 }}>
                {rule.last_scan_note.startsWith('✓') ? '✅' : 'ℹ️'}
              </span>
              <span style={{ fontSize: 11, color: rule.last_scan_note.startsWith('✓') ? '#3fb950' : '#8b949e' }}>
                {rule.last_scan_note}
              </span>
              {rule.last_scanned_at && (
                <span style={{ fontSize: 10, color: '#484f58', flexShrink: 0, marginLeft: 4 }}>
                  {new Date(rule.last_scanned_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                </span>
              )}
            </div>
          )}

          {/* Stats row */}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, marginTop: 6 }}>
            <StatChip label="DTE" value={`${rule.min_dte}–${rule.max_dte}`} />
            <StatChip
              label="Premium"
              value={
                rule.min_premium_mode === 'dollar'
                  ? `≥$${rule.min_premium_dollar?.toFixed(2) ?? '—'}`
                  : `≥${rule.min_premium_pct}%${rule.max_premium_pct ? `–${rule.max_premium_pct}%` : ''}`
              }
            />
            <StatChip label="Profit target" value={`${(rule.profit_target_pct * 100).toFixed(0)}%`} color="#3fb950" />
            {rule.min_daily_drop_pct != null && (
              <StatChip
                label="Drop trigger"
                value={`${rule.min_daily_drop_pct}%${rule.max_daily_drop_pct ? `–${rule.max_daily_drop_pct}%` : '+'}`}
                color="#d29922"
              />
            )}
            <StatChip
              label="Size"
              value={
                rule.position_size_mode === 'contracts'
                  ? `${rule.position_size_contracts ?? '?'} contract${(rule.position_size_contracts ?? 0) !== 1 ? 's' : ''}`
                  : `${(rule.position_size_pct * 100).toFixed(0)}% BP`
              }
            />
            <StatChip label="Max positions" value={String(rule.max_open_positions)} />
            <StatChip label="Scan" value={`${rule.scan_interval_minutes}m`} />
            {rule.itm_action === 'roll' ? (
              <StatChip
                label="ITM"
                value={`Roll ≤${rule.roll_when_dte}DTE → ${rule.roll_target_weeks}w out`}
                color="#c9a227"
              />
            ) : (
              <StatChip label="ITM" value="Let assign" color="#8b949e" />
            )}
            {(rule.strike_min != null || rule.strike_max != null) && (
              <StatChip
                label="Strike"
                value={`${rule.strike_min != null ? `$${rule.strike_min}` : '—'}–${rule.strike_max != null ? `$${rule.strike_max}` : '—'}`}
                color="#a5d6ff"
              />
            )}
            {(rule.min_iv_pct != null || rule.max_iv_pct != null) && (
              <StatChip
                label="IV%"
                value={`${rule.min_iv_pct != null ? `${rule.min_iv_pct}%` : '—'}–${rule.max_iv_pct != null ? `${rule.max_iv_pct}%` : '—'}`}
                color="#d2a8ff"
              />
            )}
            {rule.bid_ask_fill_pct != null && rule.bid_ask_fill_pct !== 0.5 && (
              <StatChip
                label="Fill"
                value={`${(rule.bid_ask_fill_pct * 100).toFixed(0)}% B/A`}
                color="#ffa657"
              />
            )}
          </div>
        </div>
      </div>

      {/* Actions */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0, marginLeft: 12 }}>
        <button
          onClick={onEdit}
          style={{ color: '#58a6ff', fontSize: 12, background: 'none', border: 'none', cursor: 'pointer', padding: '2px 6px' }}
          onMouseEnter={(e) => (e.currentTarget.style.color = '#79c0ff')}
          onMouseLeave={(e) => (e.currentTarget.style.color = '#58a6ff')}
        >
          Edit
        </button>
        <button
          onClick={onDelete}
          style={{ color: '#484f58', fontSize: 12, background: 'none', border: 'none', cursor: 'pointer', padding: '2px 6px' }}
          onMouseEnter={(e) => (e.currentTarget.style.color = '#f85149')}
          onMouseLeave={(e) => (e.currentTarget.style.color = '#484f58')}
        >
          Delete
        </button>
      </div>
    </div>
  )
}

function StatChip({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <span style={{ fontSize: 12, color: '#8b949e' }}>
      {label}: <span style={{ color: color ?? '#e6edf3', fontWeight: 500 }}>{value}</span>
    </span>
  )
}

// ── Shared form for create + edit ─────────────────────────────────────────────

function RuleFormModal({
  existingRule,
  onSaved,
  onCancel,
  isMobile = false,
}: {
  existingRule?: SellPutRule
  onSaved: () => void
  onCancel: () => void
  isMobile?: boolean
}) {
  const isEdit = !!existingRule

  // Derive symbolsText from existing rule's symbols array (sorted by priority)
  const initialSymbolsText = existingRule
    ? existingRule.symbols.sort((a, b) => a.priority - b.priority).map((s) => s.symbol).join(', ')
    : ''

  const [form, setForm] = useState({
    name: existingRule?.name ?? '',
    symbolsText: initialSymbolsText,
    strategy_type: (existingRule?.strategy_type ?? 'SELL_PUT') as 'SELL_PUT' | 'SELL_COVERED_CALL',
    min_dte: existingRule?.min_dte ?? 30,
    max_dte: existingRule?.max_dte ?? 45,
    // Premium
    min_premium_mode: (existingRule?.min_premium_mode ?? 'pct') as 'pct' | 'dollar',
    min_premium_pct: existingRule?.min_premium_pct ?? 1.0,
    max_premium_pct: existingRule?.max_premium_pct ?? '',
    min_premium_dollar: existingRule?.min_premium_dollar ?? 2.0,
    max_premium_dollar: existingRule?.max_premium_dollar ?? '',
    // Order fill price (0=bid, 50=mid, 100=ask)
    bid_ask_fill_pct: Math.round((existingRule?.bid_ask_fill_pct ?? 0.5) * 100),
    // Strike range
    strike_min: existingRule?.strike_min != null ? String(existingRule.strike_min) : '',
    strike_max: existingRule?.strike_max != null ? String(existingRule.strike_max) : '',
    // IV % filter
    min_iv_pct: existingRule?.min_iv_pct != null ? String(existingRule.min_iv_pct) : '',
    max_iv_pct: existingRule?.max_iv_pct != null ? String(existingRule.max_iv_pct) : '',
    // Profit
    profit_target_pct: existingRule?.profit_target_pct ?? 0.75,
    min_daily_drop_pct: existingRule?.min_daily_drop_pct != null ? String(existingRule.min_daily_drop_pct) : '',
    // Position size
    position_size_mode: (existingRule?.position_size_mode ?? 'pct') as 'pct' | 'contracts',
    position_size_pct: existingRule?.position_size_pct ?? 0.05,
    position_size_contracts: existingRule?.position_size_contracts ?? 1,
    max_open_positions: existingRule?.max_open_positions ?? 5,
    scan_interval_minutes: existingRule?.scan_interval_minutes ?? 15,
    // ITM management
    itm_action: (existingRule?.itm_action ?? 'let_assign') as 'let_assign' | 'roll',
    roll_when_dte: existingRule?.roll_when_dte ?? 7,
    roll_target_weeks: existingRule?.roll_target_weeks ?? 4,
  })
  const [saving, setSaving] = useState(false)

  const isCoveredCall = form.strategy_type === 'SELL_COVERED_CALL'

  const save = async () => {
    setSaving(true)
    const symbolsList = form.symbolsText
      .split(',')
      .map((s, i) => ({ symbol: s.trim().toUpperCase(), priority: i + 1 }))
      .filter((s) => s.symbol)

    const body = {
      name: form.name,
      symbols: symbolsList,
      strategy_type: form.strategy_type,
      min_strike_otm_pct: null,
      min_dte: form.min_dte,
      max_dte: form.max_dte,
      min_premium_mode: form.min_premium_mode,
      min_premium_pct: form.min_premium_pct,
      max_premium_pct: form.min_premium_mode === 'pct' && form.max_premium_pct !== ''
        ? parseFloat(String(form.max_premium_pct)) : null,
      min_premium_dollar: form.min_premium_mode === 'dollar' ? form.min_premium_dollar : null,
      max_premium_dollar: form.min_premium_mode === 'dollar' && form.max_premium_dollar !== ''
        ? parseFloat(String(form.max_premium_dollar)) : null,
      bid_ask_fill_pct: form.bid_ask_fill_pct / 100,
      strike_min: form.strike_min !== '' ? parseFloat(String(form.strike_min)) : null,
      strike_max: form.strike_max !== '' ? parseFloat(String(form.strike_max)) : null,
      min_iv_pct: form.min_iv_pct !== '' ? parseFloat(String(form.min_iv_pct)) : null,
      max_iv_pct: form.max_iv_pct !== '' ? parseFloat(String(form.max_iv_pct)) : null,
      profit_target_pct: form.profit_target_pct,
      min_daily_drop_pct: !isCoveredCall && form.min_daily_drop_pct
        ? parseFloat(form.min_daily_drop_pct)
        : null,
      position_size_mode: form.position_size_mode,
      position_size_pct: form.position_size_pct,
      position_size_contracts: form.position_size_mode === 'contracts' ? form.position_size_contracts : null,
      max_open_positions: form.max_open_positions,
      scan_interval_minutes: form.scan_interval_minutes,
      itm_action: form.itm_action,
      roll_when_dte: form.roll_when_dte,
      roll_target_weeks: form.roll_target_weeks,
    }

    await fetch(isEdit ? `/api/rules/${existingRule!.id}` : '/api/rules', {
      method: isEdit ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    setSaving(false)
    onSaved()
  }

  const inputStyle: React.CSSProperties = {
    width: '100%', padding: '8px 12px', fontSize: 13,
    background: '#21262d', border: '1px solid #30363d', borderRadius: 8,
    color: '#e6edf3', outline: 'none', fontFamily: 'inherit', boxSizing: 'border-box',
  }
  const labelStyle: React.CSSProperties = {
    display: 'block', fontSize: 11, fontWeight: 600, color: '#8b949e', marginBottom: 4,
  }

  const field = (label: string, key: keyof typeof form, type = 'text', step?: string) => (
    <div>
      <label style={labelStyle}>{label}</label>
      <input
        type={type} step={step}
        value={form[key] as string | number}
        onChange={(e) =>
          setForm((f) => ({
            ...f,
            [key]: type === 'number' ? parseFloat(e.target.value) || '' : e.target.value,
          }))
        }
        style={inputStyle}
        onFocus={(e) => (e.currentTarget.style.borderColor = '#58a6ff')}
        onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')}
      />
    </div>
  )

  const PillToggle = ({
    labelA, labelB, value, onChange,
  }: { labelA: string; labelB: string; value: string; onChange: (v: string) => void }) => {
    const base: React.CSSProperties = {
      flex: 1, padding: '5px 0', fontSize: 12, fontWeight: 600,
      border: 'none', cursor: 'pointer', fontFamily: 'inherit', transition: 'all 0.15s',
    }
    return (
      <div style={{ display: 'flex', background: '#21262d', border: '1px solid #30363d', borderRadius: 7, padding: 2, gap: 2 }}>
        <button type="button"
          style={{ ...base, background: value === 'a' ? '#1f6feb' : 'transparent', color: value === 'a' ? '#fff' : '#8b949e', borderRadius: 6 }}
          onClick={() => onChange('a')}>{labelA}</button>
        <button type="button"
          style={{ ...base, background: value === 'b' ? '#1f6feb' : 'transparent', color: value === 'b' ? '#fff' : '#8b949e', borderRadius: 6 }}
          onClick={() => onChange('b')}>{labelB}</button>
      </div>
    )
  }

  const strategyBtnStyle = (active: boolean): React.CSSProperties => ({
    flex: 1, padding: '8px 0', fontSize: 13, fontWeight: 600,
    border: active ? '1px solid #58a6ff' : '1px solid #30363d',
    borderRadius: 8, background: active ? '#1f2d45' : '#21262d',
    color: active ? '#58a6ff' : '#8b949e',
    cursor: isEdit ? 'not-allowed' : 'pointer',  // strategy locked when editing
    fontFamily: 'inherit', transition: 'all 0.15s', opacity: isEdit ? 0.6 : 1,
  })

  return (
    <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.75)', display: 'flex', alignItems: isMobile ? 'flex-end' : 'center', justifyContent: 'center', zIndex: 50 }}>
      <div style={{
        background: '#161b22', border: '1px solid #30363d',
        borderRadius: isMobile ? '16px 16px 0 0' : 12,
        padding: isMobile ? '20px 16px' : 24,
        width: '100%', maxWidth: isMobile ? '100%' : 560,
        maxHeight: isMobile ? '95vh' : '90vh', overflowY: 'auto',
      }}>

        {/* Title */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
          <h3 style={{ color: '#e6edf3', fontWeight: 700, fontSize: 16, margin: 0 }}>
            {isEdit ? `Edit Rule` : 'New Rule'}
          </h3>
          {isEdit && (
            <span style={{ fontSize: 11, color: '#8b949e', background: '#21262d', padding: '2px 8px', borderRadius: 4 }}>
              {existingRule!.strategy_type === 'SELL_COVERED_CALL' ? 'COVERED CALL' : 'SELL PUT'}
            </span>
          )}
        </div>

        {/* ── Strategy (locked when editing) ── */}
        <div style={{ marginBottom: 16 }}>
          {!isEdit && <label style={labelStyle}>Strategy</label>}
          {!isEdit && (
            <div style={{ display: 'flex', gap: 8 }}>
              <button type="button" style={strategyBtnStyle(form.strategy_type === 'SELL_PUT')}
                onClick={() => setForm((f) => ({ ...f, strategy_type: 'SELL_PUT' }))}>
                Sell Put 📉
              </button>
              <button type="button" style={strategyBtnStyle(form.strategy_type === 'SELL_COVERED_CALL')}
                onClick={() => setForm((f) => ({ ...f, strategy_type: 'SELL_COVERED_CALL' }))}>
                Covered Call 📈
              </button>
            </div>
          )}
          {isCoveredCall ? (
            <div style={{ marginTop: isEdit ? 0 : 8, padding: '8px 12px', background: '#1f2d45', border: '1px solid #1f6feb44', borderRadius: 8, fontSize: 12, color: '#79c0ff' }}>
              📈 Requires <strong>100 shares</strong> per contract. Max contracts = floor(shares ÷ 100).
            </div>
          ) : (
            <div style={{ marginTop: isEdit ? 0 : 8, padding: '8px 12px', background: '#1a2d1e', border: '1px solid #3fb95044', borderRadius: 8, fontSize: 12, color: '#7ee787' }}>
              💵 Requires <strong>buying power</strong> = strike × $100 per contract.
            </div>
          )}
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr', gap: 14 }}>
          {field('Rule Name', 'name')}
          {field('Symbols (comma-separated, priority order)', 'symbolsText')}
          {field('Min DTE', 'min_dte', 'number')}
          {field('Max DTE', 'max_dte', 'number')}

          {/* ── Premium Filter ── */}
          <div style={{ gridColumn: '1 / -1' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
              <label style={{ ...labelStyle, marginBottom: 0 }}>Premium Filter</label>
              <PillToggle
                labelA="% of stock price" labelB="$ amount"
                value={form.min_premium_mode === 'pct' ? 'a' : 'b'}
                onChange={(v) => setForm((f) => ({ ...f, min_premium_mode: v === 'a' ? 'pct' : 'dollar' }))}
              />
            </div>
            {form.min_premium_mode === 'pct' ? (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <div>
                  <label style={{ ...labelStyle }}>Min %</label>
                  <input type="number" step="0.1" placeholder="e.g. 1.0" value={form.min_premium_pct}
                    onChange={(e) => setForm((f) => ({ ...f, min_premium_pct: parseFloat(e.target.value) || 0 }))}
                    style={inputStyle}
                    onFocus={(e) => (e.currentTarget.style.borderColor = '#58a6ff')}
                    onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')} />
                </div>
                <div>
                  <label style={{ ...labelStyle }}>Max % (optional)</label>
                  <input type="number" step="0.1" placeholder="e.g. 5.0" value={form.max_premium_pct}
                    onChange={(e) => setForm((f) => ({ ...f, max_premium_pct: e.target.value }))}
                    style={inputStyle}
                    onFocus={(e) => (e.currentTarget.style.borderColor = '#58a6ff')}
                    onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')} />
                </div>
                <div style={{ gridColumn: '1 / -1', fontSize: 11, color: '#8b949e', marginTop: -4 }}>
                  e.g. Min 1% Max 5% on a $38 stock → premium between $0.38 – $1.90
                </div>
              </div>
            ) : (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <div>
                  <label style={{ ...labelStyle }}>Min $</label>
                  <div style={{ position: 'relative' }}>
                    <span style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: '#8b949e', fontSize: 13 }}>$</span>
                    <input type="number" step="0.01" placeholder="e.g. 1.00" value={form.min_premium_dollar}
                      onChange={(e) => setForm((f) => ({ ...f, min_premium_dollar: parseFloat(e.target.value) || 0 }))}
                      style={{ ...inputStyle, paddingLeft: 22 }}
                      onFocus={(e) => (e.currentTarget.style.borderColor = '#58a6ff')}
                      onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')} />
                  </div>
                </div>
                <div>
                  <label style={{ ...labelStyle }}>Max $ (optional)</label>
                  <div style={{ position: 'relative' }}>
                    <span style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: '#8b949e', fontSize: 13 }}>$</span>
                    <input type="number" step="0.01" placeholder="e.g. 5.00" value={form.max_premium_dollar}
                      onChange={(e) => setForm((f) => ({ ...f, max_premium_dollar: e.target.value }))}
                      style={{ ...inputStyle, paddingLeft: 22 }}
                      onFocus={(e) => (e.currentTarget.style.borderColor = '#58a6ff')}
                      onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')} />
                  </div>
                </div>
                <div style={{ gridColumn: '1 / -1', fontSize: 11, color: '#8b949e', marginTop: -4 }}>
                  Scanner requires mid-price premium between Min and Max
                </div>
              </div>
            )}
          </div>

          {/* ── Order Fill Price ── */}
          <div style={{ gridColumn: '1 / -1' }}>
            <label style={labelStyle}>
              Order Fill Price — {form.bid_ask_fill_pct === 0 ? 'Bid (aggressive fill)' : form.bid_ask_fill_pct === 100 ? 'Ask (max premium)' : form.bid_ask_fill_pct === 50 ? 'Mid (balanced)' : `${form.bid_ask_fill_pct}% between bid and ask`}
            </label>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <span style={{ fontSize: 11, color: '#8b949e', flexShrink: 0 }}>Bid</span>
              <input
                type="range" min={0} max={100} step={5} value={form.bid_ask_fill_pct}
                onChange={(e) => setForm((f) => ({ ...f, bid_ask_fill_pct: parseInt(e.target.value) }))}
                style={{ flex: 1, accentColor: '#58a6ff' }}
              />
              <span style={{ fontSize: 11, color: '#8b949e', flexShrink: 0 }}>Ask</span>
              <span style={{ fontSize: 12, color: '#e6edf3', fontWeight: 600, width: 36, textAlign: 'right', flexShrink: 0 }}>
                {form.bid_ask_fill_pct}%
              </span>
            </div>
            <div style={{ fontSize: 11, color: '#8b949e', marginTop: 4 }}>
              e.g. bid $1.00 ask $2.00 at 50% → order placed at $1.50. Lower % = easier to fill, higher % = more premium.
            </div>
          </div>

          {/* ── Strike Range ── */}
          <div>
            <label style={labelStyle}>Min Strike $ (optional)</label>
            <div style={{ position: 'relative' }}>
              <span style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: '#8b949e', fontSize: 13 }}>$</span>
              <input type="number" step="0.5" placeholder="e.g. 5.00" value={form.strike_min}
                onChange={(e) => setForm((f) => ({ ...f, strike_min: e.target.value }))}
                style={{ ...inputStyle, paddingLeft: 22 }}
                onFocus={(e) => (e.currentTarget.style.borderColor = '#58a6ff')}
                onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')} />
            </div>
          </div>
          <div>
            <label style={labelStyle}>Max Strike $ (optional)</label>
            <div style={{ position: 'relative' }}>
              <span style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: '#8b949e', fontSize: 13 }}>$</span>
              <input type="number" step="0.5" placeholder="e.g. 30.00" value={form.strike_max}
                onChange={(e) => setForm((f) => ({ ...f, strike_max: e.target.value }))}
                style={{ ...inputStyle, paddingLeft: 22 }}
                onFocus={(e) => (e.currentTarget.style.borderColor = '#58a6ff')}
                onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')} />
            </div>
          </div>

          {/* ── IV % Filter ── */}
          <div>
            <label style={labelStyle}>Min IV % (optional)</label>
            <div style={{ position: 'relative' }}>
              <input type="number" step="1" placeholder="e.g. 30" value={form.min_iv_pct}
                onChange={(e) => setForm((f) => ({ ...f, min_iv_pct: e.target.value }))}
                style={{ ...inputStyle, paddingRight: 28 }}
                onFocus={(e) => (e.currentTarget.style.borderColor = '#58a6ff')}
                onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')} />
              <span style={{ position: 'absolute', right: 12, top: '50%', transform: 'translateY(-50%)', color: '#8b949e', fontSize: 13 }}>%</span>
            </div>
          </div>
          <div>
            <label style={labelStyle}>Max IV % (optional)</label>
            <div style={{ position: 'relative' }}>
              <input type="number" step="1" placeholder="e.g. 150" value={form.max_iv_pct}
                onChange={(e) => setForm((f) => ({ ...f, max_iv_pct: e.target.value }))}
                style={{ ...inputStyle, paddingRight: 28 }}
                onFocus={(e) => (e.currentTarget.style.borderColor = '#58a6ff')}
                onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')} />
              <span style={{ position: 'absolute', right: 12, top: '50%', transform: 'translateY(-50%)', color: '#8b949e', fontSize: 13 }}>%</span>
            </div>
          </div>

          {field('Profit Target (e.g. 0.75 = 75%)', 'profit_target_pct', 'number', '0.05')}
          {!isCoveredCall && field('Daily Drop Trigger % (optional)', 'min_daily_drop_pct', 'number', '0.5')}

          {/* ── Position Size ── */}
          <div style={{ gridColumn: '1 / -1' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
              <label style={{ ...labelStyle, marginBottom: 0 }}>Position Size</label>
              <PillToggle
                labelA={isCoveredCall ? '% of shares' : '% of buying power'}
                labelB="Fixed contracts"
                value={form.position_size_mode === 'pct' ? 'a' : 'b'}
                onChange={(v) => setForm((f) => ({ ...f, position_size_mode: v === 'a' ? 'pct' : 'contracts' }))}
              />
            </div>
            {form.position_size_mode === 'pct' ? (
              <div>
                <div style={{ position: 'relative' }}>
                  <input type="number" step="0.01" min="0.01" max="1" value={form.position_size_pct}
                    onChange={(e) => setForm((f) => ({ ...f, position_size_pct: parseFloat(e.target.value) || 0 }))}
                    style={{ ...inputStyle, paddingRight: 32 }}
                    onFocus={(e) => (e.currentTarget.style.borderColor = '#58a6ff')}
                    onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')} />
                  <span style={{ position: 'absolute', right: 12, top: '50%', transform: 'translateY(-50%)', color: '#8b949e', fontSize: 13 }}>%</span>
                </div>
                <div style={{ marginTop: 4, fontSize: 11, color: '#8b949e' }}>
                  {isCoveredCall ? 'e.g. 1.0 (100%) = sell all available contracts (shares ÷ 100)' : 'e.g. 0.05 = 5% of buying power per trade'}
                </div>
              </div>
            ) : (
              <div>
                <input type="number" step="1" min="1" value={form.position_size_contracts}
                  onChange={(e) => setForm((f) => ({ ...f, position_size_contracts: parseInt(e.target.value) || 1 }))}
                  style={inputStyle}
                  onFocus={(e) => (e.currentTarget.style.borderColor = '#58a6ff')}
                  onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')} />
                <div style={{ marginTop: 4, fontSize: 11, color: '#8b949e' }}>
                  {isCoveredCall ? 'e.g. 1 = sell 1 contract (requires 100 shares). Capped by shares owned.' : 'e.g. 2 = always trade exactly 2 contracts (if buying power allows)'}
                </div>
              </div>
            )}
          </div>

          {field('Max Open Positions', 'max_open_positions', 'number')}
          {field('Scan Interval (minutes)', 'scan_interval_minutes', 'number')}
        </div>

        {/* ── Assignment Management ── */}
        <div style={{ marginTop: 20, padding: '16px', background: '#0d1117', border: '1px solid #30363d', borderRadius: 10 }}>
          <div style={{ fontSize: 12, fontWeight: 700, color: '#8b949e', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 12 }}>
            ITM / Assignment Management
          </div>

          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
            <label style={{ fontSize: 12, color: '#e6edf3', fontWeight: 500 }}>When position goes ITM</label>
            <PillToggle
              labelA="Let Assign"
              labelB="Roll"
              value={form.itm_action === 'let_assign' ? 'a' : 'b'}
              onChange={(v) => setForm((f) => ({ ...f, itm_action: v === 'a' ? 'let_assign' : 'roll' }))}
            />
          </div>

          {form.itm_action === 'let_assign' ? (
            <div style={{ padding: '8px 12px', background: '#161b22', border: '1px solid #30363d', borderRadius: 8, fontSize: 12, color: '#8b949e' }}>
              🏷️ Position will be allowed to expire and get assigned at expiration. No action taken.
            </div>
          ) : (
            <div>
              <div style={{ padding: '8px 12px', background: '#2d2214', border: '1px solid #d2992244', borderRadius: 8, fontSize: 12, color: '#d29922', marginBottom: 12 }}>
                🔄 When ITM and DTE ≤ threshold, ThetaFlow will BTC the current position and STO a new OTM option at the closest available premium.
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr', gap: 12 }}>
                <div>
                  <label style={{ display: 'block', fontSize: 11, fontWeight: 600, color: '#8b949e', marginBottom: 4 }}>
                    Roll when DTE ≤
                  </label>
                  <input
                    type="number" min="1" max="60" step="1"
                    value={form.roll_when_dte}
                    onChange={(e) => setForm((f) => ({ ...f, roll_when_dte: parseInt(e.target.value) || 7 }))}
                    style={{ ...inputStyle }}
                    onFocus={(e) => (e.currentTarget.style.borderColor = '#d29922')}
                    onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')}
                  />
                  <div style={{ marginTop: 4, fontSize: 11, color: '#8b949e' }}>days to expiry (e.g. 7)</div>
                </div>
                <div>
                  <label style={{ display: 'block', fontSize: 11, fontWeight: 600, color: '#8b949e', marginBottom: 4 }}>
                    Roll out to
                  </label>
                  <select
                    value={form.roll_target_weeks}
                    onChange={(e) => setForm((f) => ({ ...f, roll_target_weeks: parseInt(e.target.value) }))}
                    style={{ ...inputStyle, cursor: 'pointer' }}
                    onFocus={(e) => (e.currentTarget.style.borderColor = '#d29922')}
                    onBlur={(e) => (e.currentTarget.style.borderColor = '#30363d')}
                  >
                    <option value={1}>1 week out</option>
                    <option value={2}>2 weeks out</option>
                    <option value={3}>3 weeks out</option>
                    <option value={4}>4 weeks out (1 month)</option>
                    <option value={6}>6 weeks out</option>
                    <option value={8}>8 weeks out (2 months)</option>
                  </select>
                  <div style={{ marginTop: 4, fontSize: 11, color: '#8b949e' }}>from the roll date</div>
                </div>
              </div>
            </div>
          )}
        </div>

        <div style={{ display: 'flex', gap: 10, marginTop: 20, justifyContent: 'flex-end' }}>
          <button onClick={onCancel} style={{
            padding: '8px 18px', fontSize: 13, background: '#21262d',
            color: '#8b949e', border: '1px solid #30363d', borderRadius: 8, cursor: 'pointer', fontFamily: 'inherit',
          }}>
            Cancel
          </button>
          <button onClick={save} disabled={saving || !form.name} style={{
            padding: '8px 18px', fontSize: 13, fontWeight: 600,
            background: saving || !form.name ? '#21262d' : '#1f6feb',
            color: saving || !form.name ? '#484f58' : '#fff',
            border: 'none', borderRadius: 8,
            cursor: saving || !form.name ? 'not-allowed' : 'pointer',
            fontFamily: 'inherit',
          }}>
            {saving ? 'Saving…' : isEdit ? 'Save Changes' : 'Save Rule'}
          </button>
        </div>
      </div>
    </div>
  )
}
