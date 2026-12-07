/**
 * The application deadlines of the reader's saved ads as an iCalendar file (RFC 5545): one all-day
 * event per ad with a deadline, titled with the ad and linking to it. Built in the browser and
 * handed to the reader as a download; nothing is sent anywhere. Pure, for the unit tests.
 */
import type { Row } from './model.ts'

const escape = (text: string) =>
  text.replace(/[\\;,]/g, (c) => `\\${c}`).replace(/\r?\n/g, '\\n')

/** Lines longer than 75 octets fold onto continuation lines that start with a space. */
const fold = (line: string) =>
  line.length <= 74 ? line : line.match(/.{1,73}/g)!.join('\r\n ')

export function deadlines(rows: Row[], site: string, stamp: Date): string {
  const now = stamp.toISOString().replace(/[-:]/g, '').replace(/\.\d+/, '')
  const events = rows
    .filter((r) => r.ad.application_deadline)
    .flatMap((r) => {
      const day = r.ad.application_deadline!.slice(0, 10).replace(/-/g, '')
      return [
        'BEGIN:VEVENT',
        `UID:job-${r.ad.id}@${new URL(site).host}`,
        `DTSTAMP:${now}`,
        `DTSTART;VALUE=DATE:${day}`,
        `SUMMARY:${escape(`Sista dag: ${r.ad.headline} (${r.ad.employer})`)}`,
        `URL:${site}#jobbricks?ad=${encodeURIComponent(r.ad.id)}`,
        'END:VEVENT',
      ]
    })
  return [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//antonernstsson.com//jobBricks//SV',
    ...events,
    'END:VCALENDAR',
  ]
    .map(fold)
    .join('\r\n')
}
