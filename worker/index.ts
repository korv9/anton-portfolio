/**
 * The site's Worker: static assets, plus /api/jobs/*, the job assistant's owner records
 * (worker/jobs.ts): token-protected reads and writes, rate limited per visitor.
 */
import { diagnostics, type PrivateBucket } from './platform.ts'
import { auth, type AuthEnv } from './auth.ts'
import { jobs, reply, type JobsEnv } from './jobs.ts'

export type Env = JobsEnv &
  AuthEnv & {
    PLATFORM_DIAGNOSTICS?: PrivateBucket
    ASSETS: { fetch: (request: Request) => Promise<Response> }
    RATE_LIMITER?: {
      limit: (o: { key: string }) => Promise<{ success: boolean }>
    }
  }

const json = reply

/**
 * Static files, with the app shell for page addresses that are not files (wrangler.toml sets
 * not_found_handling = "none", so every miss reaches here). A missing file, anything under
 * /data/ or a last segment with an extension, answers 404 instead of index.html with 200.
 */
async function asset(request: Request, env: Env, pathname: string) {
  const found = await env.ASSETS.fetch(request)
  if (found.status !== 404) return found
  if (pathname.startsWith('/data/') || /\.[^/]*$/.test(pathname)) return found
  return env.ASSETS.fetch(new Request(new URL('/', request.url), request))
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const { pathname } = new URL(request.url)
    if (!pathname.startsWith('/api/')) return asset(request, env, pathname)
    const platform = pathname === '/api/platform/diagnostics'
    if (platform || pathname.startsWith('/api/auth/')) {
      if (!env.RATE_LIMITER)
        return json({ error: 'rate limiter is not configured' }, 503)
      const ip = request.headers.get('CF-Connecting-IP') ?? 'anonymous'
      if (
        !(
          await env.RATE_LIMITER.limit({
            key: `${platform ? 'platform' : 'auth'}:${ip}`,
          })
        ).success
      )
        return json({ error: 'too many requests' }, 429)
      return platform ? diagnostics(request, env) : auth(request, env)
    }
    if (!pathname.startsWith('/api/jobs/'))
      return json({ error: 'not found' }, 404)
    // Owner records are never served unlimited; reads and writes count separately so public
    // reads cannot use up the owner's write budget.
    if (!env.RATE_LIMITER)
      return json({ error: 'rate limiter is not configured' }, 503)
    const ip = request.headers.get('CF-Connecting-IP') ?? 'anonymous'
    const key = `jobs-${request.method === 'GET' ? 'read' : 'write'}:${ip}`
    if (!(await env.RATE_LIMITER.limit({ key })).success)
      return json({ error: 'too many requests' }, 429)
    return jobs(request, env)
  },
}
