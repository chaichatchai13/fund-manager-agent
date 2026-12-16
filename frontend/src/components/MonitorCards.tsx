import React, { useCallback, useEffect, useState } from 'react'
import { ActionButton, Field } from './FormControls'

// Put Monitor (sell puts on drops; API/code name "drop monitor") and Call Monitor (covered calls on jumps).
// Both create one-shot rules that appear in the Trading Rules list below them.

const CARD_BG = '#161b22'
const BORDER = '#30363d'
const MUTED = '#8b949e'
const GREEN = '#3fb950'
const RED = '#f85149'
const YELLOW = '#d29922'
const BLUE_BTN = '#1f6feb'

const inputStyle: React.CSSProperties = {
  background: '#0d1117', border: `1px solid ${BORDER}`, borderRadius: 8,
  color: '#e6edf3', padding: '8px 10px', fontSize: 13, width: '100%', fontFamily: 'inherit',
}

export function MonitorsSection({ onRulesChanged }: { onRulesChanged?: () => void }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 460px), 1fr))', gap: 16, marginBottom: 16, alignItems: 'start' }}>
      <DropMonitorCard onRulesChanged={onRulesChanged} />
      <CallMonitorCard onRulesChanged={onRulesChanged} />
    </div>
  )
}

function SummaryLine({ mode, enabled, extra }: { mode: string; enabled: boolean; extra: string }) {
  const label = !enabled ? 'Off' : mode === 'automatic' ? 'Fully automatic' : 'Paused rules (review first)'
  const color = !enabled ? MUTED : mode === 'automatic' ? YELLOW : GREEN
  return (
    <div style={{ marginTop: 6, fontSize: 12, color: MUTED }}>
      <span style={{ color, fontWeight: 600 }}>{label}</span> · {extra}
    </div>
  )
}

function ToggleOpen({ open, onClick }: { open: boolean; onClick: () => void }) {
  return (
    <button onClick={onClick} style={{
      background: '#21262d', border: `1px solid ${BORDER}`, borderRadius: 8, color: '#e6edf3',
      padding: '6px 10px', fontSize: 12, cursor: 'pointer', fontFamily: 'inherit', whiteSpace: 'nowrap',
    }}>
      {open ? 'Hide ▴' : 'Settings ▾'}
    </button>
  )
}

interface ActivityItem {
  id: string; created_at: string | null; event_type: string; symbol: string | null; message: string; rule_id: string | null
}

function ActivityList({ items }: { items: ActivityItem[] }) {
  return (
    <div>
      <div style={{ color: MUTED, fontSize: 12, marginBottom: 8 }}>Recent activity</div>
      <div style={{ maxHeight: 180, overflowY: 'auto', background: '#0d1117', borderRadius: 8, border: `1px solid ${BORDER}` }}>
        {items.length === 0 && <div style={{ padding: 12, color: MUTED, fontSize: 12 }}>No activity yet</div>}
        {items.map((a) => (
          <div key={a.id} style={{ padding: '8px 12px', borderBottom: `1px solid ${BORDER}`, fontSize: 12 }}>
            <div style={{ color: MUTED, marginBottom: 2 }}>
              {a.created_at ? new Date(a.created_at).toLocaleString() : '—'} · {a.event_type}
              {a.symbol ? ` · ${a.symbol}` : ''}
            </div>
            <div style={{ color: '#e6edf3' }}>{a.message}</div>
          </div>
        ))}
      </div>
    </div>
  )
}

function MsgBanner({ msg }: { msg: { text: string; ok: boolean } | null }) {
  if (!msg) return null
  return (
    <div style={{
      marginTop: 12, padding: '8px 12px', borderRadius: 8, fontSize: 12,
      background: msg.ok ? '#0d2a1a' : '#2a0d0d',
      border: `1px solid ${msg.ok ? GREEN : RED}`,
      color: msg.ok ? GREEN : RED, wordBreak: 'break-word',
    }}>
      {msg.text}
    </div>
  )
}

function NumField({ label, value, step, onChange, onCommit }: {
  label: string; value: number; step?: number; onChange: (v: number) => void; onCommit: () => void
}) {
  return (
    <Field label={label}>
      <input type="number" step={step} style={inputStyle} value={value}
        onChange={(e) => onChange(Number(e.target.value))} onBlur={onCommit} />
    </Field>
  )
}

// ── Exit settings (shared by both monitors) ─────────────────────────────────
interface ExitConfig {
  profit_target_pct: number
  stop_loss_pct: number | null
  itm_action: string
  roll_when_dte: number
  roll_target_weeks: number
}

function ExitSettings<T extends ExitConfig>({ cfg, set, save, itmHint }: {
  cfg: T
  set: (patch: Partial<T>) => void
  save: (patch: Partial<T>) => void
  itmHint: string
}) {
  const [stopText, setStopText] = useState(cfg.stop_loss_pct != null ? String(cfg.stop_loss_pct) : '')
  useEffect(() => { setStopText(cfg.stop_loss_pct != null ? String(cfg.stop_loss_pct) : '') }, [cfg.stop_loss_pct])

  return (
    <div style={{ marginBottom: 16 }}>
      <div style={{ color: MUTED, fontSize: 12, marginBottom: 8 }}>
        Exit · applies to every trade from this monitor, including open ones
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 10 }}>
        <NumField label="Profit target %" value={Math.round(cfg.profit_target_pct * 100)}
          onChange={(v) => set({ profit_target_pct: v / 100 } as Partial<T>)}
          onCommit={() => save({ profit_target_pct: cfg.profit_target_pct } as Partial<T>)} />
        <Field label="Stop-loss (× premium, blank = off)">
          <input type="number" step="0.5" min={1} placeholder="off" style={inputStyle} value={stopText}
            onChange={(e) => setStopText(e.target.value)}
            onBlur={() => {
              const v = stopText.trim() === '' ? null : Number(stopText)
              save({ stop_loss_pct: v != null && v > 1 ? v : null } as Partial<T>)
            }} />
        </Field>
        <Field label="If in the money">
          <select style={inputStyle} value={cfg.itm_action}
            onChange={(e) => save({ itm_action: e.target.value } as Partial<T>)}>
            <option value="let_assign">{itmHint}</option>
            <option value="roll">Roll out</option>
          </select>
        </Field>
        {cfg.itm_action === 'roll' && (<>
          <NumField label="Roll when DTE ≤" value={cfg.roll_when_dte}
            onChange={(v) => set({ roll_when_dte: v } as Partial<T>)}
            onCommit={() => save({ roll_when_dte: cfg.roll_when_dte } as Partial<T>)} />
          <NumField label="Roll to (weeks out)" value={cfg.roll_target_weeks}
            onChange={(v) => set({ roll_target_weeks: v } as Partial<T>)}
            onCommit={() => save({ roll_target_weeks: cfg.roll_target_weeks } as Partial<T>)} />
        </>)}
      </div>
      <div style={{ color: '#484f58', fontSize: 11, marginTop: 6 }}>
        Profit target {Math.round(cfg.profit_target_pct * 100)}% = buy back at {100 - Math.round(cfg.profit_target_pct * 100)}% of the premium received.
        {cfg.stop_loss_pct ? ` Stop-loss ${cfg.stop_loss_pct}× = buy back if the option costs ${cfg.stop_loss_pct}× the premium.` : ' No stop-loss.'}
      </div>
    </div>
  )
}

const CARD_STYLE: React.CSSProperties = {
  background: CARD_BG, border: `1px solid ${BORDER}`, borderRadius: 12, padding: '20px 24px',
}

interface MonitorConfig {
  enabled: boolean
  drop_pct: number
  otm_pct_min: number
  otm_pct_max: number
  dte_min_weeks: number
  dte_max_weeks: number
  mode: string
  interval_minutes: number
  fast_scan_interval_minutes: number
  bid_ask_fill_pct: number
  profit_target_pct: number
  stop_loss_pct: number | null
  itm_action: string
  roll_when_dte: number
  roll_target_weeks: number
  fast_scan?: { fast_scan_active: boolean; rule_ids: string[] }
}

interface WatchItem { id: number; symbol: string; added_at: string | null }

function DropMonitorCard({ onRulesChanged }: { onRulesChanged?: () => void }) {
  const [cfg, setCfg] = useState<MonitorConfig | null>(null)
  const [watchlist, setWatchlist] = useState<WatchItem[]>([])
  const [activity, setActivity] = useState<ActivityItem[]>([])
  const [symbolInput, setSymbolInput] = useState('')
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null)
  const [open, setOpen] = useState(false)

  const refresh = useCallback(async () => {
    try {
      const [c, w, a] = await Promise.all([
        fetch('/api/drop-monitor/config'),
        fetch('/api/drop-monitor/watchlist'),
        fetch('/api/drop-monitor/activity?limit=15'),
      ])
      if (c.ok) setCfg(await c.json())
      if (w.ok) setWatchlist(await w.json())
      if (a.ok) setActivity(await a.json())
    } catch { /* ignore */ }
  }, [])

  useEffect(() => { refresh() }, [refresh])

  const saveConfig = async (patch: Partial<MonitorConfig>) => {
    setSaving(true); setMsg(null)
    try {
      const res = await fetch('/api/drop-monitor/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      })
      if (res.ok) {
        setCfg(await res.json())
        setMsg({ text: 'Settings saved', ok: true })
      } else {
        setMsg({ text: 'Failed to save', ok: false })
      }
    } catch { setMsg({ text: 'Network error', ok: false }) }
    setSaving(false)
  }

  const addSymbol = async () => {
    const sym = symbolInput.trim().toUpperCase()
    if (!sym) return
    const res = await fetch('/api/drop-monitor/watchlist', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ symbol: sym }),
    })
    if (res.ok) {
      setSymbolInput('')
      await refresh()
    }
  }

  const removeSymbol = async (symbol: string) => {
    await fetch(`/api/drop-monitor/watchlist/${symbol}`, { method: 'DELETE' })
    await refresh()
  }

  const runNow = async () => {
    setSaving(true)
    const res = await fetch('/api/drop-monitor/run', { method: 'POST' })
    const data = await res.json().catch(() => ({}))
    setMsg({ text: res.ok ? `Cycle done: ${JSON.stringify(data)}` : 'Run failed', ok: res.ok })
    await refresh()
    onRulesChanged?.()
    setSaving(false)
  }

  return (
    <div style={CARD_STYLE}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8, gap: 12, flexWrap: 'wrap' }}>
        <div>
          <h2 style={{ margin: '0 0 4px', color: '#e6edf3', fontSize: 16, fontWeight: 600 }}>📉 Put Monitor</h2>
          <p style={{ margin: 0, color: MUTED, fontSize: 13 }}>
            When a watchlist stock drops ≥{cfg?.drop_pct ?? 5}% from the open, create a 1-contract sell-put rule.
          </p>
          {cfg && <SummaryLine mode={cfg.mode} enabled={cfg.enabled} extra={`${watchlist.length} symbol(s) watched`} />}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        {cfg && (
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, color: '#e6edf3', fontSize: 13 }}>
            <input
              type="checkbox"
              checked={cfg.enabled}
              onChange={(e) => saveConfig({ enabled: e.target.checked })}
              style={{ accentColor: BLUE_BTN }}
            />
            Enabled
          </label>
        )}
          <ToggleOpen open={open} onClick={() => setOpen(!open)} />
        </div>
      </div>

      {open && (<>

      {cfg?.fast_scan?.fast_scan_active && (
        <div style={{
          background: '#2a1f0a', border: `1px solid ${YELLOW}`, borderRadius: 8,
          padding: '8px 12px', marginBottom: 12, color: YELLOW, fontSize: 12,
        }}>
          Fast scan active (every {cfg.fast_scan_interval_minutes} min) for {cfg.fast_scan.rule_ids.length} monitor rule(s) until the order is placed
        </div>
      )}

      {cfg && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 10, marginBottom: 16 }}>
          <Field label="Drop %">
            <input type="number" style={inputStyle} value={cfg.drop_pct}
              onChange={(e) => setCfg({ ...cfg, drop_pct: Number(e.target.value) })}
              onBlur={() => saveConfig({ drop_pct: cfg.drop_pct })} />
          </Field>
          <Field label="OTM % min (below price)">
            <input type="number" style={inputStyle} value={cfg.otm_pct_min}
              onChange={(e) => setCfg({ ...cfg, otm_pct_min: Number(e.target.value) })}
              onBlur={() => saveConfig({ otm_pct_min: cfg.otm_pct_min })} />
          </Field>
          <Field label="OTM % max (below price)">
            <input type="number" style={inputStyle} value={cfg.otm_pct_max}
              onChange={(e) => setCfg({ ...cfg, otm_pct_max: Number(e.target.value) })}
              onBlur={() => saveConfig({ otm_pct_max: cfg.otm_pct_max })} />
          </Field>
          <Field label="DTE weeks min">
            <input type="number" style={inputStyle} value={cfg.dte_min_weeks}
              onChange={(e) => setCfg({ ...cfg, dte_min_weeks: Number(e.target.value) })}
              onBlur={() => saveConfig({ dte_min_weeks: cfg.dte_min_weeks })} />
          </Field>
          <Field label="DTE weeks max">
            <input type="number" style={inputStyle} value={cfg.dte_max_weeks}
              onChange={(e) => setCfg({ ...cfg, dte_max_weeks: Number(e.target.value) })}
              onBlur={() => saveConfig({ dte_max_weeks: cfg.dte_max_weeks })} />
          </Field>
          <Field label="Drop check every (min)">
            <input type="number" style={inputStyle} value={cfg.interval_minutes}
              onChange={(e) => setCfg({ ...cfg, interval_minutes: Number(e.target.value) })}
              onBlur={() => saveConfig({ interval_minutes: cfg.interval_minutes })} />
          </Field>
          <Field label="Fast scan every (min, 1–15) · both monitors">
            <input type="number" min={1} max={15} step={1} style={inputStyle} value={cfg.fast_scan_interval_minutes}
              onChange={(e) => setCfg({ ...cfg, fast_scan_interval_minutes: Number(e.target.value) })}
              onBlur={() => {
                const v = Math.min(15, Math.max(1, Math.round(cfg.fast_scan_interval_minutes || 1)))
                setCfg({ ...cfg, fast_scan_interval_minutes: v })
                saveConfig({ fast_scan_interval_minutes: v })
              }} />
          </Field>
          <Field label="Mode">
            <select
              style={inputStyle}
              value={cfg.mode}
              onChange={(e) => saveConfig({ mode: e.target.value })}
            >
              <option value="paused">Auto-create + paused</option>
              <option value="automatic">Fully automatic</option>
            </select>
          </Field>
          <Field label="Fill (0=bid…1=ask)">
            <input type="number" step="0.05" style={inputStyle} value={cfg.bid_ask_fill_pct}
              onChange={(e) => setCfg({ ...cfg, bid_ask_fill_pct: Number(e.target.value) })}
              onBlur={() => saveConfig({ bid_ask_fill_pct: cfg.bid_ask_fill_pct })} />
          </Field>
        </div>
      )}

      {cfg && (
        <ExitSettings cfg={cfg} itmHint="Let assign (buy the shares)"
          set={(patch) => setCfg({ ...cfg, ...patch })} save={saveConfig} />
      )}

      <div style={{ marginBottom: 16 }}>
        <div style={{ color: MUTED, fontSize: 12, marginBottom: 8 }}>Watchlist</div>
        <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
          <input
            style={{ ...inputStyle, flex: 1 }}
            placeholder="Add symbol e.g. TSLA"
            value={symbolInput}
            onChange={(e) => setSymbolInput(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && addSymbol()}
          />
          <ActionButton label="Add" onClick={addSymbol} primary />
          <ActionButton label={saving ? '…' : 'Run now'} onClick={runNow} disabled={saving} />
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          {watchlist.length === 0 && <span style={{ color: MUTED, fontSize: 12 }}>No symbols yet</span>}
          {watchlist.map((w) => (
            <span key={w.id} style={{
              background: '#0d1117', border: `1px solid ${BORDER}`, borderRadius: 16,
              padding: '4px 10px', fontSize: 12, color: '#e6edf3', display: 'inline-flex', gap: 8, alignItems: 'center',
            }}>
              {w.symbol}
              <button onClick={() => removeSymbol(w.symbol)} style={{
                background: 'transparent', border: 'none', color: RED, cursor: 'pointer', fontSize: 14, padding: 0, lineHeight: 1,
              }}>×</button>
            </span>
          ))}
        </div>
      </div>

      <ActivityList items={activity} />

      <MsgBanner msg={msg} />
      </>)}
    </div>
  )
}

interface CallConfig {
  enabled: boolean
  jump_pct: number
  otm_pct_min: number
  otm_pct_max: number
  dte_min_weeks: number
  dte_max_weeks: number
  allocation_pct: number
  mode: string
  interval_minutes: number
  bid_ask_fill_pct: number
  profit_target_pct: number
  stop_loss_pct: number | null
  itm_action: string
  roll_when_dte: number
  roll_target_weeks: number
}

interface CallHolding {
  symbol: string
  shares: number
  total_lots: number
  covered_lots: number
  free_lots: number
  price: number | null
  open: number | null
  next_trigger_price: number | null
  triggers_today: number
  contracts_per_trigger: number
}

function CallMonitorCard({ onRulesChanged }: { onRulesChanged?: () => void }) {
  const [cfg, setCfg] = useState<CallConfig | null>(null)
  const [holdings, setHoldings] = useState<CallHolding[]>([])
  const [activity, setActivity] = useState<ActivityItem[]>([])
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null)
  const [open, setOpen] = useState(false)

  const refresh = useCallback(async () => {
    try {
      const [c, h, a] = await Promise.all([
        fetch('/api/call-monitor/config'),
        fetch('/api/call-monitor/holdings'),
        fetch('/api/call-monitor/activity?limit=15'),
      ])
      if (c.ok) setCfg(await c.json())
      if (h.ok) setHoldings(await h.json())
      if (a.ok) setActivity(await a.json())
    } catch { /* ignore */ }
  }, [])

  useEffect(() => { refresh() }, [refresh])

  const saveConfig = async (patch: Partial<CallConfig>) => {
    setSaving(true); setMsg(null)
    try {
      const res = await fetch('/api/call-monitor/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      })
      if (res.ok) {
        setCfg(await res.json())
        setMsg({ text: 'Settings saved', ok: true })
        refresh()
      } else {
        const err = await res.json().catch(() => null)
        setMsg({ text: err?.detail?.[0]?.msg ?? 'Failed to save', ok: false })
      }
    } catch { setMsg({ text: 'Network error', ok: false }) }
    setSaving(false)
  }

  const runNow = async () => {
    setSaving(true)
    const res = await fetch('/api/call-monitor/run', { method: 'POST' })
    const data = await res.json().catch(() => ({}))
    setMsg({ text: res.ok ? `Cycle done: ${JSON.stringify(data)}` : 'Run failed', ok: res.ok })
    await refresh()
    onRulesChanged?.()
    setSaving(false)
  }

  const set = (patch: Partial<CallConfig>) => cfg && setCfg({ ...cfg, ...patch })
  const eligible = holdings.length

  return (
    <div style={CARD_STYLE}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8, gap: 12, flexWrap: 'wrap' }}>
        <div>
          <h2 style={{ margin: '0 0 4px', color: '#e6edf3', fontSize: 16, fontWeight: 600 }}>📈 Call Monitor</h2>
          <p style={{ margin: 0, color: MUTED, fontSize: 13 }}>
            When a stock you hold 100+ shares of jumps ≥{cfg?.jump_pct ?? 5}%, sell {cfg?.allocation_pct ?? 50}% of its lots as covered calls — and more on each further jump.
          </p>
          {cfg && <SummaryLine mode={cfg.mode} enabled={cfg.enabled} extra={`${eligible} eligible holding(s)`} />}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          {cfg && (
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, color: '#e6edf3', fontSize: 13 }}>
              <input type="checkbox" checked={cfg.enabled}
                onChange={(e) => saveConfig({ enabled: e.target.checked })} style={{ accentColor: BLUE_BTN }} />
              Enabled
            </label>
          )}
          <ToggleOpen open={open} onClick={() => setOpen(!open)} />
        </div>
      </div>

      {open && cfg && (<>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 10, margin: '12px 0 16px' }}>
          <NumField label="Jump %" value={cfg.jump_pct} onChange={(v) => set({ jump_pct: v })} onCommit={() => saveConfig({ jump_pct: cfg.jump_pct })} />
          <NumField label="Sell % of lots per jump" value={cfg.allocation_pct} onChange={(v) => set({ allocation_pct: v })} onCommit={() => saveConfig({ allocation_pct: cfg.allocation_pct })} />
          <NumField label="OTM % min (above price)" value={cfg.otm_pct_min} onChange={(v) => set({ otm_pct_min: v })} onCommit={() => saveConfig({ otm_pct_min: cfg.otm_pct_min })} />
          <NumField label="OTM % max (above price)" value={cfg.otm_pct_max} onChange={(v) => set({ otm_pct_max: v })} onCommit={() => saveConfig({ otm_pct_max: cfg.otm_pct_max })} />
          <NumField label="DTE weeks min" value={cfg.dte_min_weeks} onChange={(v) => set({ dte_min_weeks: v })} onCommit={() => saveConfig({ dte_min_weeks: cfg.dte_min_weeks })} />
          <NumField label="DTE weeks max" value={cfg.dte_max_weeks} onChange={(v) => set({ dte_max_weeks: v })} onCommit={() => saveConfig({ dte_max_weeks: cfg.dte_max_weeks })} />
          <NumField label="Jump check every (min)" value={cfg.interval_minutes} onChange={(v) => set({ interval_minutes: v })} onCommit={() => saveConfig({ interval_minutes: cfg.interval_minutes })} />
          <Field label="Mode">
            <select style={inputStyle} value={cfg.mode} onChange={(e) => saveConfig({ mode: e.target.value })}>
              <option value="paused">Auto-create + paused</option>
              <option value="automatic">Fully automatic</option>
            </select>
          </Field>
          <NumField label="Fill (0=bid…1=ask)" step={0.05} value={cfg.bid_ask_fill_pct} onChange={(v) => set({ bid_ask_fill_pct: v })} onCommit={() => saveConfig({ bid_ask_fill_pct: cfg.bid_ask_fill_pct })} />
        </div>

        <ExitSettings cfg={cfg} itmHint="Let shares be called away" set={set} save={saveConfig} />

        <div style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
            <span style={{ color: MUTED, fontSize: 12 }}>Eligible holdings (100+ shares)</span>
            <ActionButton label={saving ? '…' : 'Run now'} onClick={runNow} disabled={saving} />
          </div>
          {holdings.length === 0 ? (
            <div style={{ color: MUTED, fontSize: 12 }}>No holdings with 100+ shares (or Schwab not connected).</div>
          ) : (
            <div style={{ overflowX: 'auto', background: '#0d1117', borderRadius: 8, border: `1px solid ${BORDER}` }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
                <thead>
                  <tr style={{ color: MUTED, textAlign: 'left' }}>
                    {['Symbol', 'Shares', 'Calls sold / lots', 'Price', 'Next trigger', 'Calls per jump', 'Jumps today'].map((h) => (
                      <th key={h} style={{ padding: '8px 10px', fontWeight: 500, borderBottom: `1px solid ${BORDER}`, whiteSpace: 'nowrap' }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {holdings.map((h) => (
                    <tr key={h.symbol} style={{ color: '#e6edf3' }}>
                      <td style={{ padding: '8px 10px', fontWeight: 600 }}>{h.symbol}</td>
                      <td style={{ padding: '8px 10px' }}>{h.shares}</td>
                      <td style={{ padding: '8px 10px', color: h.free_lots === 0 ? MUTED : undefined }}>
                        {h.covered_lots} / {h.total_lots}{h.free_lots === 0 ? ' (all covered)' : ''}
                      </td>
                      <td style={{ padding: '8px 10px' }}>{h.price != null ? `$${h.price.toFixed(2)}` : '—'}</td>
                      <td style={{ padding: '8px 10px' }}>{h.next_trigger_price != null ? `$${h.next_trigger_price.toFixed(2)}` : '—'}</td>
                      <td style={{ padding: '8px 10px' }}>{h.contracts_per_trigger}</td>
                      <td style={{ padding: '8px 10px' }}>{h.triggers_today}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <ActivityList items={activity} />
        <MsgBanner msg={msg} />
      </>)}
    </div>
  )
}
