/**
 * The dashboard card and grid that project pages are built from: cards in a
 * 12-column grid, each with an optional slicer. Numbers come from the caller, which reads them
 * from public/data; nothing here knows a value.
 */
import { useId } from 'react'
import './dash.css'

type Slicer = {
  label: string
  value: string
  options: { value: string; label: string }[]
  onChange: (value: string) => void
}

export function SlicerSelect({ slicer }: { slicer: Slicer }) {
  // The label names the select alone; wrapped, its name would include the chosen option.
  const id = useId()
  return (
    <label className="dk-slicer">
      <span id={id}>{slicer.label}</span>
      <select
        aria-labelledby={id}
        value={slicer.value}
        onChange={(e) => slicer.onChange(e.target.value)}
      >
        {slicer.options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  )
}
