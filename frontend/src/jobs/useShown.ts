/** How many items of a list are open, remembered by address so Back returns to the same length. */
import { useEffect, useState } from 'react'

const PAGE = 40
const before = new Map<string, number>()

export function useShown(list: string) {
  const [limit, setLimit] = useState(
    () => before.get(list + location.hash) ?? PAGE,
  )
  // After every render: a filter changes the address while the list stays mounted.
  useEffect(() => {
    before.set(list + location.hash, limit)
  })
  return [limit, () => setLimit(limit + PAGE)] as const
}
