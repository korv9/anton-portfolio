import React from 'react'
import ReactDOM from 'react-dom/client'
import '@fontsource/space-grotesk/400.css'
import '@fontsource/space-grotesk/500.css'
import '@fontsource/space-grotesk/600.css'
import '@fontsource/space-grotesk/700.css'
import '@fontsource/ibm-plex-mono/400.css'
import '@fontsource/ibm-plex-mono/500.css'
import App from './App'
import './styles.css'
import './pages.css'
import './design-system.css'
import './tokens.css'
import './ui/bricks/bricks.css'

// Cloudflare Web Analytics: cookieless page views, on only when the build sets the site token
// (VITE_CF_BEACON_TOKEN, a Workers Builds variable; see docs/platform/deploy.md).
const beaconToken = import.meta.env.VITE_CF_BEACON_TOKEN
if (beaconToken) {
  const beacon = document.createElement('script')
  beacon.defer = true
  beacon.src = 'https://static.cloudflareinsights.com/beacon.min.js'
  beacon.dataset.cfBeacon = JSON.stringify({ token: beaconToken })
  document.head.append(beacon)
}

// After a deploy an open tab can ask for chunks that are gone. Reload once for the new build; a
// second failure within a minute falls through to PageBoundary instead of looping.
window.addEventListener('vite:preloadError', (event) => {
  const key = 'anton-portfolio-chunk-reload'
  try {
    if (Date.now() - Number(sessionStorage.getItem(key)) < 60_000) return
    sessionStorage.setItem(key, String(Date.now()))
  } catch {
    return
  }
  event.preventDefault()
  location.reload()
})

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
