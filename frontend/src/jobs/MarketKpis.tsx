/**
 * Three crisp white KPI cards for the Market view:
 *   1. New ads in the latest complete week
 *   2. Median days from publication to removal
 *   3. Fastest rising technology (YoY share change)
 */
import { l } from '../i18n'
import { monthName, num } from './labels'
import {
  latestWeek,
  medianClose,
  topRise,
  type MarketFiles,
} from './market-figures'

export default function Kpis({ f }: { f: MarketFiles }) {
  const week = latestWeek(f.weekly)
  const close = medianClose(f.closing)
  const rise = topRise(f.skills)
  const items = [
    week && {
      key: 'week',
      label: l(
        `New ads · week ${week.week.iso_week}`,
        `Nya annonser · vecka ${week.week.iso_week}`,
      ),
      value: num(week.week.ads),
      sub: l('Data/IT across Sweden', 'Data/IT i hela Sverige'),
    },
    close && {
      key: 'close',
      label: l('Median time to close', 'Mediantid till stängning'),
      value: l(
        `${num(close.median_days_open!, 1)} days`,
        `${num(close.median_days_open!, 1)} dagar`,
      ),
      sub: l('From publish to removal', 'Från publicering till borttagning'),
    },
    rise && {
      key: 'rise',
      label: l(
        `Fastest rising · ${monthName(f.skills!.month)}`,
        `Ökar snabbast · ${monthName(f.skills!.month)}`,
      ),
      value: rise.skill,
      accent: l(
        `+${num(rise.share_yoy_pp, 1)} pp YoY`,
        `+${num(rise.share_yoy_pp, 1)} p.e. YoY`,
      ),
      sub: rise.role_family.replace(/_/g, ' '),
    },
  ].filter((k): k is NonNullable<typeof k> => Boolean(k))
  if (!items.length) return null
  return (
    <div className="ja-market-kpis">
      {items.map((k) => (
        <div key={k.key} className="ja-card ja-market-kpi">
          <span className="ja-label">{k.label}</span>
          <strong className="ja-pulse-big">
            {k.value}
            {k.accent && <span className="ja-market-delta"> {k.accent}</span>}
          </strong>
          <span className="ja-muted">{k.sub}</span>
        </div>
      ))}
    </div>
  )
}
