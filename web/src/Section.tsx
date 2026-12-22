import { useEffect, useRef, useState, type ReactNode } from 'react'

const KEY = 'matbook.instructional.open'
function savedOpen(): string[] {
  try {
    const value = JSON.parse(localStorage.getItem(KEY) ?? '[]')
    return Array.isArray(value) ? value : []
  } catch {
    return []
  }
}
function remember(id: string, open: boolean) {
  const rest = savedOpen().filter((x) => x !== id)
  try {
    localStorage.setItem(KEY, JSON.stringify(open ? [...rest, id] : rest))
  } catch {
    // Private browsing: the choice just lasts until the page is closed.
  }
}

/**
 * A folded part of a page. This browser remembers which ones are open, and a link to
 * its #id opens it. The contents exist only while it is open, so folding also stops a video.
 */
export function Section({
  id,
  title,
  children,
}: {
  id: string
  title: string
  children: ReactNode
}) {
  const ref = useRef<HTMLDetailsElement>(null)
  const [open, setOpen] = useState(
    () => location.hash === '#' + id || savedOpen().includes(id),
  )
  useEffect(() => {
    function follow() {
      if (location.hash !== '#' + id) return
      setOpen(true)
      ref.current?.scrollIntoView()
    }
    follow()
    window.addEventListener('hashchange', follow)
    return () => window.removeEventListener('hashchange', follow)
  }, [id])
  return (
    <details
      className="page-section"
      id={id}
      ref={ref}
      open={open}
      onToggle={(e) => {
        if (e.target !== e.currentTarget) return // a list inside it
        setOpen(e.currentTarget.open)
        remember(id, e.currentTarget.open)
      }}
    >
      <summary>
        <h2>{title}</h2>
      </summary>
      {open && children}
    </details>
  )
}
