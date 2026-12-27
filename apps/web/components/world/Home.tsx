'use client'
import dynamic from 'next/dynamic'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useEffect, useRef, useState } from 'react'
import { PRODUCTS } from '@/lib/products'
const WorldScene = dynamic(() => import('./WorldScene'), { ssr: false })

export default function Home() {
  const router = useRouter(), labels = useRef<(HTMLElement | null)[]>([])
  const [env, setEnv] = useState<{ webgl: boolean; reduced: boolean; intro: string | null } | null>(null)
  const [active, setActive] = useState<string | null>(null), [hovered, setHovered] = useState<string | null>(null)
  useEffect(() => {
    const c = document.createElement('canvas')
    setEnv({ webgl: !!(c.getContext('webgl2') || c.getContext('webgl')), reduced: matchMedia('(prefers-reduced-motion: reduce)').matches, intro: new URLSearchParams(location.search).get('from') })
    PRODUCTS.forEach(p => router.prefetch(`/${p.slug}`))
  }, [router])
  const select = (slug: string) => {
    if (active) return
    setActive(slug); setHovered(null)
    setTimeout(() => router.push(`/${slug}`), env?.reduced ? 0 : 1150)
  }
  const accent = PRODUCTS.find(p => p.slug === active)?.color ?? '#4fd1ff'
  return (
    <main className="fixed inset-0" style={{ background: 'radial-gradient(ellipse at 50% 45%, #0a3a5e 0%, #052039 55%, #021120 100%)' }}>
      {env?.webgl && <WorldScene active={active} intro={env.intro} reduced={env.reduced} hovered={hovered} labels={labels} onSelect={select} onHover={setHovered} />}
      {env && !env.webgl && (
        <nav aria-label="Products" className="absolute inset-0 grid place-content-center gap-4 p-6 sm:grid-cols-2">
          {PRODUCTS.map(p => <Link key={p.slug} href={`/${p.slug}`} className="rounded-2xl border p-6 text-center font-semibold" style={{ borderColor: p.color }}>{p.title}</Link>)}
        </nav>
      )}
      {env?.webgl && PRODUCTS.map((p, i) => (
        <button key={p.slug} ref={el => { labels.current[i] = el }} onClick={() => select(p.slug)} onFocus={() => setHovered(p.slug)} onBlur={() => setHovered(null)}
          aria-label={`Open ${p.title}`}
          className="absolute left-0 top-0 whitespace-nowrap rounded-full border bg-[#031425]/70 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] backdrop-blur-sm sm:px-4 sm:text-xs"
          style={{ borderColor: p.color + (hovered === p.slug ? 'ff' : '66'), boxShadow: hovered === p.slug ? `0 0 22px ${p.color}88` : 'none', opacity: 0 }}>
          {p.title}
        </button>
      ))}
      <header className="pointer-events-none absolute left-5 top-5 transition-opacity duration-500 sm:left-8 sm:top-7" style={{ opacity: active ? 0 : 1 }}>
        <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">JusticeLens</h1>
        <p className="mt-1 text-xs text-sky-100/70 sm:text-sm">Legal intelligence, starting with Pakistan</p>
      </header>
      <p className="pointer-events-none absolute inset-x-0 bottom-5 px-4 text-center text-xs text-sky-100/70 transition-opacity duration-500 sm:bottom-7 sm:text-sm" style={{ opacity: active ? 0 : 1 }}>See the Law. Know Your Rights. Protect Your Future.</p>
      <div aria-hidden className="pointer-events-none absolute inset-0 transition-opacity duration-500" style={{ background: `radial-gradient(circle, ${accent}55, #031425 70%)`, opacity: active ? 1 : 0, transitionDelay: active ? '650ms' : '0ms' }} />
    </main>
  )
}
