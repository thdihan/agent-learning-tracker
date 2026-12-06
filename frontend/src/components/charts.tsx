import { shortDay } from '../lib/format'
import { type KeyboardEvent, type PointerEvent, type ReactNode, useEffect, useRef, useState } from 'react'

/** Chart chrome from DESIGN.md: one series per chart, recessive hairline grid, text in text tokens. */
const C = {
  series: 'var(--color-primary)',
  grid: 'var(--color-hairline)',
  axis: 'var(--color-ink-subtle)',
  surface: 'var(--color-canvas)', // the 2px ring around the end dot
  ink: 'var(--color-ink)',
}

function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const ro = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  return [ref, width]
}

/** Clean tick values from 0 to a rounded maximum. */
function ticks(max: number, count = 4): number[] {
  const raw = max / count
  const mag = 10 ** Math.floor(Math.log10(raw || 1))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw
  return Array.from({ length: Math.ceil(max / step) + 1 }, (_, i) => +(i * step).toFixed(6))
}


function xTickIndexes(n: number, width: number): number[] {
  const slots = Math.max(2, Math.min(6, Math.floor(width / 90)))
  if (n <= slots) return Array.from({ length: n }, (_, i) => i)
  return Array.from({ length: slots }, (_, i) => Math.round((i * (n - 1)) / (slots - 1)))
}

interface Readout {
  title: string
  rows: { value: string; label: string }[]
}

function Tooltip({ x, width, readout }: { x: number; width: number; readout: Readout }) {
  const left = Math.min(Math.max(x + 12, 0), Math.max(0, width - 180))
  return (
    <div
      className="pointer-events-none absolute top-0 z-10 w-[168px] rounded-md border border-hairline-strong bg-surface-2 px-3 py-2 shadow-[0_4px_16px_rgb(0_0_0/0.4)]"
      style={{ left }}
      role="status"
    >
      <p className="text-caption text-ink-subtle">{readout.title}</p>
      {readout.rows.map((r) => (
        <p key={r.label} className="mt-0.5 flex items-baseline justify-between gap-2 tabular">
          <span className="text-body-sm font-semibold text-ink">{r.value}</span>
          <span className="text-caption text-ink-subtle">{r.label}</span>
        </p>
      ))}
    </div>
  )
}

interface ChartProps<T> {
  data: T[]
  value: (d: T) => number
  day: (d: T) => string
  max?: number
  format: (v: number) => string
  readout: (d: T) => Readout
  label: string
  height?: number
}

/** Keyboard and pointer share one active index; the tooltip follows it. */
function useActive(n: number) {
  const [active, setActive] = useState<number | null>(null)
  const onKeyDown = (e: KeyboardEvent) => {
    if (!n) return
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
    if (step) {
      e.preventDefault()
      setActive((a) => Math.min(n - 1, Math.max(0, (a ?? n - 1) + step)))
    } else if (e.key === 'Home') setActive(0)
    else if (e.key === 'End') setActive(n - 1)
    else if (e.key === 'Escape') setActive(null)
  }
  return { active, setActive, onKeyDown }
}

const PAD = { top: 12, right: 56, bottom: 24, left: 40 }

function Axes({ yTicks, y, w, format, xIdx, x, days }: {
  yTicks: number[]
  y: (v: number) => number
  w: number
  format: (v: number) => string
  xIdx: number[]
  x: (i: number) => number
  days: string[]
}) {
  return (
    <g fontSize="11" style={{ fill: C.axis }} className="tabular">
      {yTicks.map((t) => (
        <g key={t}>
          <line x1={PAD.left} x2={w - PAD.right} y1={y(t)} y2={y(t)} style={{ stroke: C.grid }} strokeWidth="1" shapeRendering="crispEdges" />
          <text x={PAD.left - 8} y={y(t)} dy="0.32em" textAnchor="end">
            {format(t)}
          </text>
        </g>
      ))}
      {xIdx.map((i, k) => (
        <text
          key={i}
          x={x(i)}
          y={y(0) + 17}
          textAnchor={k === 0 && xIdx.length > 1 ? 'start' : k === xIdx.length - 1 && xIdx.length > 1 ? 'end' : 'middle'}
        >
          {shortDay(days[i])}
        </text>
      ))}
    </g>
  )
}

/** A single line with a light area wash, an end dot and value, and a crosshair readout. */
export function LineChart<T>({ data, value, day, max, format, readout, label, height = 200 }: ChartProps<T>) {
  const [ref, w] = useWidth<HTMLDivElement>()
  const { active, setActive, onKeyDown } = useActive(data.length)
  const n = data.length
  const top = max ?? Math.max(...data.map(value), 0)
  const yTicks = ticks(top || 1)
  const yMax = yTicks[yTicks.length - 1]
  const plotW = Math.max(1, w - PAD.left - PAD.right)
  const x = (i: number) => PAD.left + (n > 1 ? (i / (n - 1)) * plotW : plotW / 2)
  const y = (v: number) => PAD.top + (1 - v / yMax) * (height - PAD.top - PAD.bottom)
  const pts = data.map((d, i) => `${x(i).toFixed(1)},${y(value(d)).toFixed(1)}`)
  const days = data.map(day)

  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    const i = n > 1 ? Math.round(((e.clientX - rect.left - PAD.left) / plotW) * (n - 1)) : 0
    setActive(Math.min(n - 1, Math.max(0, i)))
  }
  const last = n - 1

  return (
    <div ref={ref} className="relative">
      {w > 0 && n > 0 && (
        <svg
          width={w}
          height={height}
          role="img"
          aria-label={`${label}. Use the arrow keys to read values.`}
          tabIndex={0}
          onKeyDown={onKeyDown}
          onPointerMove={onMove}
          onPointerLeave={() => setActive(null)}
          onBlur={() => setActive(null)}
          className="block touch-pan-y rounded-sm"
        >
          <Axes yTicks={yTicks} y={y} w={w} format={format} xIdx={xTickIndexes(n, plotW)} x={x} days={days} />
          <polygon points={`${x(0)},${y(0)} ${pts.join(' ')} ${x(last)},${y(0)}`} style={{ fill: C.series }} opacity="0.1" />
          <polyline points={pts.join(' ')} fill="none" style={{ stroke: C.series }} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
          {active != null && (
            <line x1={x(active)} x2={x(active)} y1={PAD.top} y2={y(0)} style={{ stroke: C.axis }} strokeWidth="1" shapeRendering="crispEdges" />
          )}
          <circle cx={x(active ?? last)} cy={y(value(data[active ?? last]))} r="4" style={{ fill: C.series, stroke: C.surface }} strokeWidth="2" />
          <text x={x(last) + 8} y={y(value(data[last]))} dy="0.32em" fontSize="12" fontWeight="600" style={{ fill: C.ink }} className="tabular">
            {format(value(data[last]))}
          </text>
        </svg>
      )}
      {active != null && <Tooltip x={x(active)} width={w} readout={readout(data[active])} />}
    </div>
  )
}

/** Daily columns, capped at 24px, rounded at the data end, square at the baseline. */
export function ColumnChart<T>({ data, value, day, format, readout, label, height = 168 }: ChartProps<T>) {
  const [ref, w] = useWidth<HTMLDivElement>()
  const { active, setActive, onKeyDown } = useActive(data.length)
  const n = data.length
  const yTicks = ticks(Math.max(...data.map(value), 1), 3)
  const yMax = yTicks[yTicks.length - 1]
  const plotW = Math.max(1, w - PAD.left - PAD.right)
  const band = plotW / Math.max(1, n)
  const barW = Math.max(1, Math.min(24, band - 2)) // 2px surface gap between neighbours
  const x = (i: number) => PAD.left + band * i + band / 2
  const y = (v: number) => PAD.top + (1 - v / yMax) * (height - PAD.top - PAD.bottom)
  const days = data.map(day)

  const bar = (v: number, cx: number) => {
    const h = y(0) - y(v)
    if (h <= 0) return ''
    const r = Math.min(4, barW / 2, h)
    const l = cx - barW / 2
    const t = y(v)
    return `M${l},${y(0)}V${t + r}Q${l},${t} ${l + r},${t}H${l + barW - r}Q${l + barW},${t} ${l + barW},${t + r}V${y(0)}Z`
  }

  return (
    <div ref={ref} className="relative">
      {w > 0 && n > 0 && (
        <svg
          width={w}
          height={height}
          role="img"
          aria-label={`${label}. Use the arrow keys to read values.`}
          tabIndex={0}
          onKeyDown={onKeyDown}
          onPointerLeave={() => setActive(null)}
          onBlur={() => setActive(null)}
          className="block touch-pan-y rounded-sm"
        >
          <Axes yTicks={yTicks} y={y} w={w} format={format} xIdx={xTickIndexes(n, plotW)} x={x} days={days} />
          {data.map((d, i) => (
            <g key={days[i]} onPointerEnter={() => setActive(i)}>
              <rect x={x(i) - band / 2} y={PAD.top} width={band} height={y(0) - PAD.top} fill="transparent" />
              <path d={bar(value(d), x(i))} style={{ fill: C.series }} opacity={active == null || active === i ? 1 : 0.55} />
            </g>
          ))}
          {active != null && value(data[active]) === 0 && (
            <line x1={x(active) - barW / 2} x2={x(active) + barW / 2} y1={y(0) - 1} y2={y(0) - 1} style={{ stroke: C.axis }} strokeWidth="2" />
          )}
        </svg>
      )}
      {active != null && <Tooltip x={x(active)} width={w} readout={readout(data[active])} />}
    </div>
  )
}

/** A chart section with a table view one click away, so no value is reachable only by hovering. */
export function ChartSection({ title, caption, table, children }: {
  title: string
  caption?: ReactNode
  table: ReactNode
  children: ReactNode
}) {
  const [asTable, setAsTable] = useState(false)
  return (
    <section className="border-t border-hairline pt-5 pb-8">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <div>
          <h2 className="text-heading text-ink">{title}</h2>
          {caption && <p className="mt-0.5 text-body-sm text-ink-subtle">{caption}</p>}
        </div>
        <button
          type="button"
          onClick={() => setAsTable((v) => !v)}
          aria-pressed={asTable}
          className="h-7 rounded-sm px-2 text-caption text-ink-subtle transition-colors duration-150 hover:bg-surface-1 hover:text-ink"
        >
          {asTable ? 'Show chart' : 'Show table'}
        </button>
      </div>
      {asTable ? <div className="max-h-72 overflow-y-auto rounded-md border border-hairline">{table}</div> : children}
    </section>
  )
}

