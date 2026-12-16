import { useEffect, useState, useCallback } from 'react'

function useIsMobile(bp = 768) {
  const [m, setM] = useState(() => window.innerWidth < bp)
  useEffect(() => {
    const h = () => setM(window.innerWidth < bp)
    window.addEventListener('resize', h)
    return () => window.removeEventListener('resize', h)
  }, [bp])
  return m
}

const CARD_BG = '#161b22'
const BORDER = '#30363d'
const MUTED = '#8b949e'
const GREEN = '#3fb950'
const RED = '#f85149'
const YELLOW = '#d29922'
const BLUE_BTN = '#1f6feb'

interface SchwabStatus {
  connected: boolean
  mock_mode: boolean
  token_file_exists: boolean
  token_expiry: string | null
  refresh_token_expiry: string | null
  error: string | null
  account_hash_preview: string | null
}

function fmtDate(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return d.toLocaleString('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function isExpiringSoon(iso: string | null, withinHours = 24): boolean {
  if (!iso) return false
  const diff = new Date(iso).getTime() - Date.now()
  return diff < withinHours * 3600 * 1000 && diff > 0
}

function isExpired(iso: string | null): boolean {
  if (!iso) return false
  return new Date(iso).getTime() < Date.now()
}

export function SettingsPanel() {
  const [status, setStatus] = useState<SchwabStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [actionLoading, setActionLoading] = useState<string | null>(null)
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null)
  const isMobile = useIsMobile()

  const fetchStatus = async () => {
    try {
      const res = await fetch('/api/schwab/status')
      if (res.ok) setStatus(await res.json())
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchStatus()
    const params = new URLSearchParams(window.location.search)
    if (params.get('schwab_connected')) {
      setMessage({ text: 'Schwab connected successfully!', ok: true })
      window.history.replaceState({}, '', '/')
    } else if (params.get('schwab_error')) {
      setMessage({ text: `Schwab error: ${params.get('schwab_error')}`, ok: false })
      window.history.replaceState({}, '', '/')
    }
  }, [])

  const handleReconnect = () => {
    window.location.href = '/api/schwab/connect'
  }

  const handleRefresh = async () => {
    setActionLoading('refresh')
    setMessage(null)
    try {
      const res = await fetch('/api/schwab/refresh', { method: 'POST' })
      const data = await res.json()
      if (data.success) {
        setMessage({ text: 'Token refreshed successfully.', ok: true })
        await fetchStatus()
      } else {
        setMessage({ text: `Refresh failed: ${data.error ?? 'Unknown error'}`, ok: false })
      }
    } catch {
      setMessage({ text: 'Refresh request failed.', ok: false })
    } finally {
      setActionLoading(null)
    }
  }

  const handleReinitialize = async () => {
    setActionLoading('reinit')
    setMessage(null)
    try {
      const res = await fetch('/api/schwab/reconnect', { method: 'POST' })
      const data = await res.json()
      if (data.success) {
        setMessage({ text: 'Schwab reconnected successfully.', ok: true })
        await fetchStatus()
      } else {
        setMessage({ text: `Reconnect failed: ${data.status?.error ?? 'Unknown error'}`, ok: false })
      }
    } catch {
      setMessage({ text: 'Reconnect request failed.', ok: false })
    } finally {
      setActionLoading(null)
    }
  }

  const connColor = status?.connected ? GREEN : RED
  const connLabel = status?.mock_mode ? 'MOCK MODE' : status?.connected ? 'CONNECTED' : 'DISCONNECTED'

  const refreshExpired = isExpired(status?.refresh_token_expiry ?? null)
  const refreshSoon = isExpiringSoon(status?.refresh_token_expiry ?? null, 48)
  const accessSoon = isExpiringSoon(status?.token_expiry ?? null, 1)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>

      <AIModelCard />
      <DropMonitorCard />

      {/* Schwab Connection Card */}
      <div style={{ background: CARD_BG, border: `1px solid ${BORDER}`, borderRadius: 12, padding: isMobile ? '16px 14px' : '20px 24px' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
          <h2 style={{ margin: 0, color: '#e6edf3', fontSize: 16, fontWeight: 600 }}>Schwab Connection</h2>
          <span style={{
            background: status?.connected ? '#1a3a2a' : '#3a1a1a',
            color: connColor,
            padding: '3px 10px',
            borderRadius: 6,
            fontSize: 12,
            fontWeight: 600,
            letterSpacing: '0.5px',
          }}>
            {loading ? '...' : connLabel}
          </span>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr', gap: 10, marginBottom: 20 }}>
          <StatusRow label="Account" value={status?.account_hash_preview ?? '—'} />
          <StatusRow label="Token file" value={status?.token_file_exists ? 'Present' : 'Missing'} valueColor={status?.token_file_exists ? GREEN : RED} />
          <StatusRow
            label="Access token expires"
            value={fmtDate(status?.token_expiry ?? null)}
            valueColor={accessSoon ? YELLOW : undefined}
          />
          <StatusRow
            label="Refresh token expires"
            value={fmtDate(status?.refresh_token_expiry ?? null)}
            valueColor={refreshExpired ? RED : refreshSoon ? YELLOW : undefined}
          />
        </div>

        {status?.error && (
          <div style={{
            background: '#3a1a1a', border: `1px solid ${RED}`, borderRadius: 8,
            padding: '10px 14px', marginBottom: 16, color: RED, fontSize: 13,
          }}>
            {status.error}
          </div>
        )}

        {refreshExpired && (
          <div style={{
            background: '#2a1a1a', border: `1px solid ${RED}`, borderRadius: 8,
            padding: '10px 14px', marginBottom: 16, color: '#e6edf3', fontSize: 13,
          }}>
            ⚠️ <strong>Refresh token expired.</strong> You need to reconnect via Schwab OAuth below.
          </div>
        )}
        {refreshSoon && !refreshExpired && (
          <div style={{
            background: '#2a1f0a', border: `1px solid ${YELLOW}`, borderRadius: 8,
            padding: '10px 14px', marginBottom: 16, color: '#e6edf3', fontSize: 13,
          }}>
            ⚠️ <strong>Refresh token expiring soon.</strong> Reconnect within 48 hours to avoid interruption.
          </div>
        )}

        {message && (
          <div style={{
            background: message.ok ? '#0d2a1a' : '#2a0d0d',
            border: `1px solid ${message.ok ? GREEN : RED}`,
            borderRadius: 8, padding: '10px 14px', marginBottom: 16,
            color: message.ok ? GREEN : RED, fontSize: 13,
          }}>
            {message.text}
          </div>
        )}

        <div style={{ display: 'flex', flexDirection: isMobile ? 'column' : 'row', gap: 10 }}>
          <ActionButton
            label="Reconnect via Schwab OAuth"
            onClick={handleReconnect}
            disabled={!!actionLoading || !!status?.mock_mode}
            primary fullWidth={isMobile}
          />
          <ActionButton
            label={actionLoading === 'refresh' ? 'Refreshing…' : 'Refresh Access Token'}
            onClick={handleRefresh}
            disabled={!!actionLoading || !!status?.mock_mode || refreshExpired}
            title={refreshExpired ? 'Refresh token expired — use Reconnect instead' : undefined}
            fullWidth={isMobile}
          />
          <ActionButton
            label={actionLoading === 'reinit' ? 'Reconnecting…' : 'Reinitialize Client'}
            onClick={handleReinitialize}
            disabled={!!actionLoading}
            title="Re-read token from DB/file without OAuth flow"
            fullWidth={isMobile}
          />
        </div>

        {status?.mock_mode && (
          <p style={{ color: MUTED, fontSize: 12, margin: '12px 0 0' }}>
            Mock mode is enabled (MOCK_SCHWAB=true) — OAuth actions are disabled.
          </p>
        )}
      </div>

      <div style={{ background: CARD_BG, border: `1px solid ${BORDER}`, borderRadius: 12, padding: isMobile ? '16px 14px' : '20px 24px' }}>
        <h2 style={{ margin: '0 0 12px', color: '#e6edf3', fontSize: 16, fontWeight: 600 }}>How to reconnect</h2>
        <ol style={{ color: MUTED, fontSize: 13, margin: 0, paddingLeft: 20, lineHeight: 2 }}>
          <li>Make sure <code style={{ color: '#e6edf3' }}>SCHWAB_CALLBACK_URL</code> in your <code style={{ color: '#e6edf3' }}>.env</code> points to <code style={{ color: '#e6edf3' }}>https://yourdomain.com/api/schwab/callback</code></li>
          <li>This URL must also be registered in your <a href="https://developer.schwab.com" target="_blank" rel="noreferrer" style={{ color: BLUE_BTN }}>Schwab developer app</a></li>
          <li>Click <strong style={{ color: '#e6edf3' }}>Reconnect via Schwab OAuth</strong> above</li>
          <li>Log in to Schwab and approve the app</li>
          <li>You&apos;ll be redirected back here automatically</li>
        </ol>
      </div>

      <div style={{ background: CARD_BG, border: `1px solid ${BORDER}`, borderRadius: 12, padding: isMobile ? '16px 14px' : '20px 24px' }}>
        <h2 style={{ margin: '0 0 8px', color: '#e6edf3', fontSize: 16, fontWeight: 600 }}>Notifications</h2>
        <p style={{ color: MUTED, fontSize: 13, margin: 0, lineHeight: 1.6 }}>
          Alerts and drop-monitor events are delivered via <strong style={{ color: '#e6edf3' }}>browser push</strong> only.
          Configure VAPID keys in <code style={{ color: '#e6edf3' }}>.env</code> and allow notifications in your browser.
        </p>
      </div>

    </div>
  )
}

function StatusRow({ label, value, valueColor }: { label: string; value: string; valueColor?: string }) {
  return (
    <div style={{ background: '#0d1117', borderRadius: 8, padding: '10px 14px' }}>
      <div style={{ color: MUTED, fontSize: 11, marginBottom: 2 }}>{label}</div>
      <div style={{ color: valueColor ?? '#e6edf3', fontSize: 13, fontWeight: 500 }}>{value}</div>
    </div>
  )
}

interface AIProvider {
  id: string
  label: string
  configured: boolean
  supports_agent?: boolean
}

const PROVIDER_ICONS: Record<string, string> = {
  grok:   '⚫',
  claude: '🟠',
  gpt:    '🟢',
  gemini: '🔵',
}

function AIModelCard() {
  const [active, setActive] = useState<string | null>(null)
  const [providers, setProviders] = useState<AIProvider[]>([])
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null)

  const fetchModel = useCallback(async () => {
    try {
      const res = await fetch('/api/ai/model')
      if (res.ok) {
        const data = await res.json()
        setActive(data.active)
        setProviders(data.providers)
      }
    } catch { /* ignore */ }
  }, [])

  useEffect(() => { fetchModel() }, [fetchModel])

  const select = async (id: string) => {
    if (id === active) return
    setSaving(true); setMsg(null)
    try {
      const res = await fetch('/api/ai/model', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider: id }),
      })
      if (res.ok) {
        setActive(id)
        const p = providers.find(p => p.id === id)
        setMsg({ text: `Switched to ${p?.label ?? id}`, ok: true })
      } else {
        setMsg({ text: 'Failed to switch model', ok: false })
      }
    } catch { setMsg({ text: 'Network error', ok: false }) }
    setSaving(false)
  }

  return (
    <div style={{ background: CARD_BG, border: `1px solid ${BORDER}`, borderRadius: 12, padding: '20px 24px' }}>
      <div style={{ marginBottom: 16 }}>
        <h2 style={{ margin: '0 0 4px', color: '#e6edf3', fontSize: 16, fontWeight: 600 }}>🤖 AI Model</h2>
        <p style={{ margin: 0, color: MUTED, fontSize: 13 }}>
          Used for Agent Chat (tool-use) and Social Intel summaries. Default is Claude (Anthropic).
          Gemini is optional for summaries only — agent falls back to Claude if selected.
        </p>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 10, marginBottom: 16 }}>
        {providers.map((p) => {
          const isActive = p.id === active
          const disabled = !p.configured || saving
          return (
            <button
              key={p.id}
              onClick={() => !disabled && select(p.id)}
              disabled={disabled}
              title={!p.configured ? 'API key not configured — add to .env' : undefined}
              style={{
                padding: '12px 16px',
                borderRadius: 10,
                border: isActive
                  ? `2px solid ${GREEN}`
                  : `1px solid ${disabled ? '#21262d' : BORDER}`,
                background: isActive ? '#0d2a1a' : disabled ? '#0d1117' : '#21262d',
                cursor: disabled ? 'not-allowed' : 'pointer',
                textAlign: 'left',
                opacity: disabled && !isActive ? 0.45 : 1,
                transition: 'all 0.15s',
                fontFamily: 'inherit',
              }}
              onMouseEnter={(e) => { if (!disabled) e.currentTarget.style.borderColor = '#58a6ff' }}
              onMouseLeave={(e) => { e.currentTarget.style.borderColor = isActive ? GREEN : disabled ? '#21262d' : BORDER }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 }}>
                <span style={{ fontSize: 16 }}>{PROVIDER_ICONS[p.id]}</span>
                {isActive && (
                  <span style={{ fontSize: 10, fontWeight: 700, color: GREEN, background: '#1a3028', padding: '1px 6px', borderRadius: 4 }}>
                    ACTIVE
                  </span>
                )}
                {!p.configured && (
                  <span style={{ fontSize: 10, color: '#484f58', background: '#21262d', padding: '1px 6px', borderRadius: 4 }}>
                    NO KEY
                  </span>
                )}
              </div>
              <div style={{ color: isActive ? '#e6edf3' : MUTED, fontSize: 13, fontWeight: 600 }}>{p.label}</div>
              {p.supports_agent === false && (
                <div style={{ color: '#484f58', fontSize: 11, marginTop: 2 }}>Summaries only</div>
              )}
              {!p.configured && (
                <div style={{ color: '#484f58', fontSize: 11, marginTop: 2 }}>Add key to .env</div>
              )}
            </button>
          )
        })}
      </div>

      {msg && (
        <div style={{
          padding: '8px 12px', borderRadius: 8, fontSize: 13,
          background: msg.ok ? '#0d2a1a' : '#2a0d0d',
          border: `1px solid ${msg.ok ? GREEN : RED}`,
          color: msg.ok ? GREEN : RED,
        }}>
          {msg.text}
        </div>
      )}
    </div>
  )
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
  fast_scan?: { fast_scan_active: boolean; rule_ids: string[] }
}

interface WatchItem { id: number; symbol: string; added_at: string | null }
interface ActivityItem {
  id: string; created_at: string | null; event_type: string; symbol: string | null; message: string; rule_id: string | null
}

function DropMonitorCard() {
  const [cfg, setCfg] = useState<MonitorConfig | null>(null)
  const [watchlist, setWatchlist] = useState<WatchItem[]>([])
  const [activity, setActivity] = useState<ActivityItem[]>([])
  const [symbolInput, setSymbolInput] = useState('')
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null)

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
    setSaving(false)
  }

  const inputStyle: React.CSSProperties = {
    background: '#0d1117', border: `1px solid ${BORDER}`, borderRadius: 8,
    color: '#e6edf3', padding: '8px 10px', fontSize: 13, width: '100%', fontFamily: 'inherit',
  }

  return (
    <div style={{ background: CARD_BG, border: `1px solid ${BORDER}`, borderRadius: 12, padding: '20px 24px' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8, gap: 12, flexWrap: 'wrap' }}>
        <div>
          <h2 style={{ margin: '0 0 4px', color: '#e6edf3', fontSize: 16, fontWeight: 600 }}>📉 Drop Monitor → Sell Puts</h2>
          <p style={{ margin: 0, color: MUTED, fontSize: 13 }}>
            Watch symbols for ≥drop% moves, rank by IV, create sell-put rules. Default mode creates paused rules for review.
          </p>
        </div>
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
      </div>

      {cfg?.fast_scan?.fast_scan_active && (
        <div style={{
          background: '#2a1f0a', border: `1px solid ${YELLOW}`, borderRadius: 8,
          padding: '8px 12px', marginBottom: 12, color: YELLOW, fontSize: 12,
        }}>
          Fast scan active (every {cfg.fast_scan_interval_minutes} min) for {cfg.fast_scan.rule_ids.length} rule(s) until the order is placed
        </div>
      )}

      {cfg && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 10, marginBottom: 16 }}>
          <Field label="Drop %">
            <input type="number" style={inputStyle} value={cfg.drop_pct}
              onChange={(e) => setCfg({ ...cfg, drop_pct: Number(e.target.value) })}
              onBlur={() => saveConfig({ drop_pct: cfg.drop_pct })} />
          </Field>
          <Field label="OTM % min">
            <input type="number" style={inputStyle} value={cfg.otm_pct_min}
              onChange={(e) => setCfg({ ...cfg, otm_pct_min: Number(e.target.value) })}
              onBlur={() => saveConfig({ otm_pct_min: cfg.otm_pct_min })} />
          </Field>
          <Field label="OTM % max">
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
          <Field label="Fast scan every (min, 1–15)">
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

      <div>
        <div style={{ color: MUTED, fontSize: 12, marginBottom: 8 }}>Recent activity</div>
        <div style={{ maxHeight: 180, overflowY: 'auto', background: '#0d1117', borderRadius: 8, border: `1px solid ${BORDER}` }}>
          {activity.length === 0 && (
            <div style={{ padding: 12, color: MUTED, fontSize: 12 }}>No activity yet</div>
          )}
          {activity.map((a) => (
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

      {msg && (
        <div style={{
          marginTop: 12, padding: '8px 12px', borderRadius: 8, fontSize: 12,
          background: msg.ok ? '#0d2a1a' : '#2a0d0d',
          border: `1px solid ${msg.ok ? GREEN : RED}`,
          color: msg.ok ? GREEN : RED,
          wordBreak: 'break-word',
        }}>
          {msg.text}
        </div>
      )}
    </div>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <span style={{ color: MUTED, fontSize: 11 }}>{label}</span>
      {children}
    </label>
  )
}

function ActionButton({
  label, onClick, disabled, primary, title, fullWidth,
}: {
  label: string
  onClick: () => void
  disabled?: boolean
  primary?: boolean
  title?: string
  fullWidth?: boolean
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      title={title}
      style={{
        padding: '10px 16px',
        borderRadius: 8,
        fontSize: 13,
        fontWeight: 500,
        cursor: disabled ? 'not-allowed' : 'pointer',
        border: primary ? 'none' : `1px solid ${BORDER}`,
        background: primary ? BLUE_BTN : '#21262d',
        color: disabled ? MUTED : '#e6edf3',
        opacity: disabled ? 0.6 : 1,
        fontFamily: 'inherit',
        transition: 'all 0.15s',
        width: fullWidth ? '100%' : undefined,
        textAlign: 'center',
        whiteSpace: 'nowrap',
      }}
    >
      {label}
    </button>
  )
}
