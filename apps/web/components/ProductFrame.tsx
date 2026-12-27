'use client'
import Link from 'next/link'
import { useState } from 'react'
import type { Product } from '@/lib/products'
import { useAuth } from './auth/AuthProvider'
import { btn, btn2, card, ErrorBox, input, Spinner } from './ui'

function AuthForm() {
  const { signIn } = useAuth(), [reg, setReg] = useState(false), [e, setE] = useState(''), [p, setP] = useState(''), [err, setErr] = useState(''), [busy, setBusy] = useState(false)
  const go = async (ev: React.FormEvent) => { ev.preventDefault(); setBusy(true); setErr(''); try { await signIn(e, p, reg) } catch (x: any) { setErr(x.message) } finally { setBusy(false) } }
  return (
    <form onSubmit={go} className={`${card} mx-auto max-w-md space-y-4`}>
      <h2 className="text-lg font-semibold">{reg ? 'Create your account' : 'Sign in to continue'}</h2>
      <p className="text-sm text-sky-100/70">Your documents are private to your account.</p>
      <label className="block text-sm">Email<input className={`${input} mt-1`} type="email" required autoComplete="email" value={e} onChange={x => setE(x.target.value)} /></label>
      <label className="block text-sm">Password{reg && ' (at least 10 characters)'}<input className={`${input} mt-1`} type="password" required minLength={reg ? 10 : 1} autoComplete={reg ? 'new-password' : 'current-password'} value={p} onChange={x => setP(x.target.value)} /></label>
      {err && <ErrorBox msg={err} />}
      <div className="flex items-center gap-3"><button className={btn} disabled={busy}>{busy ? 'Please wait…' : reg ? 'Create account' : 'Sign in'}</button>
        <button type="button" className="text-sm underline underline-offset-4" onClick={() => { setReg(!reg); setErr('') }}>{reg ? 'I already have an account' : 'Create an account'}</button></div>
    </form>)
}

function Consent() {
  const { setConsent } = useAuth(), [err, setErr] = useState('')
  return (
    <div className={`${card} mx-auto max-w-xl space-y-3`}>
      <h2 className="text-lg font-semibold">Before you use AI analysis</h2>
      <p className="text-sm text-sky-100/80">Document text and your questions are sent to Groq for AI analysis. If live legal research is enabled, your rights questions are also sent to Tavily; common identifiers such as CNIC and phone numbers are removed first, but names and addresses are not. Search embeddings use the configured local BGE model by default. Do not upload anything you are not comfortable sharing with the configured services. You can delete any document you upload.</p>
      {err && <ErrorBox msg={err} />}
      <button className={btn} onClick={() => setConsent(true).catch(x => setErr(x.message))}>I agree</button>
    </div>)
}

export default function ProductFrame({ product: p, children }: { product: Product; children: React.ReactNode }) {
  const { user, ready, signOut } = useAuth()
  return (
    <div className="portal-enter fixed inset-0 overflow-y-auto" style={{ ['--accent' as string]: p.color, background: `radial-gradient(circle at 50% 0%, ${p.color}33, transparent 50%), #031425` }}>
      <div className="mx-auto max-w-4xl px-5 py-6 sm:px-8">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <Link href={`/?from=${p.slug}`} className={btn2}>Back to world map</Link>
          {user && <div className="flex items-center gap-3 text-xs text-sky-100/70"><span>{user.email}</span><button className="underline underline-offset-4" onClick={signOut}>Sign out</button></div>}
        </header>
        <h1 className="mt-8 text-3xl font-semibold tracking-tight sm:text-4xl" style={{ textShadow: `0 0 40px ${p.color}66` }}>{p.title}</h1>
        <p className="mt-2 max-w-xl text-sky-100/75">{p.summary}</p>
        <main className="mt-8 pb-16">{!ready ? <Spinner label="Loading…" /> : !user ? <AuthForm /> : !user.ai_consent ? <Consent /> : children}</main>
      </div>
    </div>)
}
