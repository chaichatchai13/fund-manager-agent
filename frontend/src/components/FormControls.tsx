import React from 'react'

const BORDER = '#30363d'
const MUTED = '#8b949e'
const BLUE_BTN = '#1f6feb'

export function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <span style={{ color: MUTED, fontSize: 11 }}>{label}</span>
      {children}
    </label>
  )
}

export function ActionButton({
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
