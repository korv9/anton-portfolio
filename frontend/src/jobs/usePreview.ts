/**
 * The newest ads from preview.json, a few kilobytes of the same release as the full files, shown
 * while those load. They have titles and places but no facts, so a filter that needs facts hides them.
 */
import { useEffect, useState } from 'react'
import { fetchJson } from '../dataSource'
import type { Row } from './model'
import { DEFAULT_QUERY, search, type Query } from './query'

type Preview = {
  ads: Pick<
    Row['ad'],
    | 'id'
    | 'headline'
    | 'employer'
    | 'municipality'
    | 'region'
    | 'occupation'
    | 'published'
  >[]
}
/** What a preview ad can be filtered on. */
const KNOWN: (keyof Query)[] = [
  'role',
  'place',
  'q',
  'stack',
  'group',
  'view',
  'feed',
  'since',
  'open',
]

export function usePreview(wanted: boolean, query: Query): Row[] {
  const [rows, setRows] = useState<Row[]>([])
  useEffect(() => {
    if (!wanted) return
    let live = true
    fetchJson<Preview>('job-assistant/preview.json').then(
      ({ ads }) =>
        live &&
        setRows(
          ads.map((ad) => ({
            ad: { source_url: '', first_seen: '', ...ad } as Row['ad'],
            reviewId: ad.id,
            features: [],
          })) as Row[],
        ),
      // Releases before the file existed have none; the page then waits for the full data.
      () => {},
    )
    return () => {
      live = false
    }
  }, [wanted])
  const unknown = (Object.keys(DEFAULT_QUERY) as (keyof Query)[]).some(
    (k) => !KNOWN.includes(k) && query[k] !== DEFAULT_QUERY[k],
  )
  return !wanted || unknown || !rows.length
    ? []
    : search(rows, { ...query, sort: 'published' })
}
