export type Locale = 'en' | 'sv'

const storageKey = 'anton-portfolio-language'

/** English unless the address (?lang=sv) or the reader's last choice says Swedish. */
function initialLocale(): Locale {
  if (typeof location === 'undefined') return 'en'
  let saved: string | null = new URLSearchParams(location.search).get('lang')
  try {
    saved ??= localStorage.getItem(storageKey)
  } catch {
    /* Private browsing can block storage. */
  }
  return saved === 'sv' ? 'sv' : 'en'
}

let locale: Locale = initialLocale()

export function setLocale(next: Locale) {
  locale = next
  document.documentElement.lang = next
  try {
    localStorage.setItem(storageKey, next)
  } catch {
    /* Private browsing can block storage. */
  }
  // The address carries the choice, so a shared link opens in the same language.
  const url = new URL(location.href)
  url.searchParams.set('lang', next)
  history.replaceState(history.state, '', url)
  window.dispatchEvent(new Event('localechange'))
}

export function currentLocale() {
  return locale
}
export function l(en: string, sv: string) {
  return locale === 'sv' ? sv : en
}
