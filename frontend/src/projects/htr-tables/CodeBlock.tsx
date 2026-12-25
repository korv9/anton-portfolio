import { useState } from 'react'
import { l } from '../../i18n'

export default function CodeBlock({ code }: { code: string }) {
  const [copied, setCopied] = useState(false)

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div className="htr-code-wrap">
      <button type="button" className="htr-copy-btn" onClick={copy}>
        {copied ? l('Copied', 'Kopierad') : l('Copy', 'Kopiera')}
      </button>
      <pre>
        <code>{code}</code>
      </pre>
    </div>
  )
}
