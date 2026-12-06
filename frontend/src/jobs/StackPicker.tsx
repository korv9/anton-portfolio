/**
 * The reader's own stack: the technologies they pick from features.json (stack.ts). Picked ones
 * show as chips that remove themselves; a search adds any technology of the catalogue; the most
 * common ones not picked yet add with one click; and "Learn next" lists the technologies that would
 * make the most open ads a good fit. The choice lives in the address and on this device.
 */
import { useState } from 'react'
import { l } from '../i18n'
import type { Feature, Row } from './model'
import { nextToLearn } from './stack'
import { pct } from './labels'

type Props = {
  catalogue: Feature[]
  stack: string[]
  rows: Row[]
  onStack: (stack: string[]) => void
  defaultOpen?: boolean
}

export default function StackPicker({
  catalogue,
  stack,
  rows,
  onStack,
  defaultOpen = false,
}: Props) {
  const [text, setText] = useState('')
  const [open] = useState(defaultOpen)
  const picked = new Set(stack)
  const add = (name: string) => {
    if (!picked.has(name)) onStack([...stack, name])
    setText('')
  }
  const common = catalogue.filter((f) => !picked.has(f.name)).slice(0, 12)
  const next = stack.length ? nextToLearn(rows, stack) : []
  return (
    <details className="ja-stack" open={open || undefined}>
      <summary className="ja-label">
        {l('My stack (ranks results)', 'Min stack (rangordnar)')}
        {stack.length > 0 && ` (${stack.length})`}
      </summary>
      <p className="ja-filter-hint">
        {l(
          'Sorts ads by how many of their skills you cover — never hides ads.',
          'Sorterar annonser efter hur många tekniker du täcker — döljer inga annonser.',
        )}
      </p>
      {stack.length > 0 && (
        <ul className="ja-tags ja-stack-picked">
          {stack.map((name) => (
            <li key={name}>
              <button
                type="button"
                aria-label={l(`Remove ${name}`, `Ta bort ${name}`)}
                onClick={() => onStack(stack.filter((s) => s !== name))}
              >
                {name} <span aria-hidden="true">×</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <label className="ja-stack-search">
        <span className="ja-label">
          {l('Add a technology', 'Lägg till en teknik')}
        </span>
        <input
          list="ja-stack-catalogue"
          value={text}
          onChange={(e) => {
            const name = catalogue.find(
              (f) => f.name.toLowerCase() === e.target.value.toLowerCase(),
            )?.name
            if (name) add(name)
            else setText(e.target.value)
          }}
        />
        <datalist id="ja-stack-catalogue">
          {catalogue
            .filter((f) => !picked.has(f.name))
            .map((f) => (
              <option key={f.name} value={f.name} />
            ))}
        </datalist>
      </label>
      <p className="ja-label">{l('Most asked for', 'Mest efterfrågade')}</p>
      <ul className="ja-tags">
        {common.map((f) => (
          <li key={f.name}>
            <button type="button" onClick={() => add(f.name)}>
              + {f.name} <span className="ja-count">{pct(f.share * 100)}</span>
            </button>
          </li>
        ))}
      </ul>
      {next.length > 0 && (
        <>
          <p className="ja-label">{l('Learn next', 'Lär dig härnäst')}</p>
          <ul className="ja-tags">
            {next.map(([name, n]) => (
              <li key={name}>
                <button type="button" onClick={() => add(name)}>
                  + {name}{' '}
                  <span className="ja-count">
                    {l(`${n} more ads`, `${n} fler annonser`)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </details>
  )
}
