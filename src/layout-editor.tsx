import { useState } from 'react'
import { Grid2X2, Pencil, RotateCcw, Save } from 'lucide-react'
import type { RoomView } from './monitoring'
import { Button } from './ui'

export const columns = 6
type Placement = { column: number; row: number; width: number; height: number }
export type Layout = Record<string, Placement>
const overlaps = (a: Placement, b: Placement) =>
  a.column < b.column + b.width && a.column + a.width > b.column &&
  a.row < b.row + b.height && a.row + a.height > b.row

export function fillLayout(rooms: RoomView[], saved: Layout = {}): Layout {
  const layout = { ...saved }
  for (const { id } of rooms) {
    if (layout[id]) continue
    for (let i = 0; ; i++) {
      const slot = { column: i % 3 * 2 + 1, row: Math.floor(i / 3) + 1, width: 2, height: 1 }
      if (Object.values(layout).every(other => !overlaps(slot, other))) {
        layout[id] = slot
        break
      }
    }
  }
  return layout
}

export function LayoutEditor({ rooms, saved, onSave, renderPlan }: {
  rooms: RoomView[]; saved?: Layout; onSave: (layout: Layout) => void; renderPlan: (layout: Layout, selected: string, onRoom: (id: string) => void) => React.ReactNode
}) {
  const [draft, setDraft] = useState(() => fillLayout(rooms, saved))
  const [selected, setSelected] = useState(rooms[0].id)
  const [preview, setPreview] = useState(draft)
  const fields = [
    { key: 'column', label: 'Column', min: 1, max: columns - 1 },
    { key: 'row', label: 'Row', min: 1, max: Math.max(12, rooms.length * 2) },
    { key: 'width', label: 'Width (columns)', min: 2, max: columns },
    { key: 'height', label: 'Height (rows)', min: 1, max: 4 },
  ] as const
  const values = Object.values(draft)
  const error = values.some(rect => fields.some(({ key, min, max }) => !Number.isInteger(rect[key]) || rect[key] < min || rect[key] > max) || rect.column + rect.width - 1 > columns)
    ? 'Enter valid dimensions and keep each room inside the six-column grid.'
    : values.some((rect, i) => values.slice(i + 1).some(other => overlaps(rect, other)))
      ? 'Rooms overlap. Move or resize a room before saving.' : ''

  return <div className="grid gap-4 border-t border-[var(--line)] px-4 pt-4">
    <div className="flex flex-wrap items-center gap-2 font-semibold"><Pencil size={16} /> Floor plan editor</div>
    <p className="muted">Select a room, then set its position and size. Empty cells can represent corridors or open space. Edits are saved for this demo session only.</p>
    <label className="form-field max-w-sm">Room to edit
      <select value={selected} onChange={event => setSelected(event.target.value)}>
        {rooms.map(room => <option value={room.id} key={room.id}>{room.fullId} · {room.name}</option>)}
      </select>
    </label>
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{fields.map(({ key, label, min, max }) =>
      <label className="form-field" key={key}>{label}<input type="number" min={min} max={max} value={Number.isNaN(draft[selected][key]) ? '' : draft[selected][key]} onChange={event => {
        setDraft({ ...draft, [selected]: { ...draft[selected], [key]: event.target.valueAsNumber } })
        if (!error) setPreview(draft)
      }} /></label>)}</div>
    {error && <p className="text-alert" role="alert">{error} Showing the last valid preview.</p>}
    <div className="flex flex-wrap gap-2">
      <Button onClick={() => { if (!error) setPreview(draft); setDraft(fillLayout(rooms)) }}><RotateCcw size={16} /> Auto arrange</Button>
      <Button variant="primary" disabled={Boolean(error)} onClick={() => onSave(draft)}><Save size={16} /> Save layout</Button>
    </div>
    <div className="flex items-center gap-2 muted"><Grid2X2 size={16} /> Layout preview</div>
    {renderPlan(error ? preview : draft, selected, setSelected)}
  </div>
}
