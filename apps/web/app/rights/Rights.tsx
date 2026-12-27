'use client'
import { useEffect, useRef, useState } from 'react'
import { btn, btn2, card, ErrorBox, input, Notice, Spinner } from '@/components/ui'
import { ApiError, api, saveText } from '@/lib/api'

type Turn = { role: 'user' | 'assistant'; content: string; reply?: any }
type Jurisdiction = 'Punjab' | 'Sindh' | 'KP' | 'Balochistan' | 'ICT'

const JURISDICTIONS: Jurisdiction[] = ['Punjab', 'Sindh', 'KP', 'Balochistan', 'ICT']

const verificationLabel = (status: string) => ({
  verified_current: 'Verified current',
  official_text_found: 'Official text found',
  unverified: 'Unverified',
  no_verified_source_found: 'No verified source found',
}[status] ?? 'Unverified')

export function Rights() {
  const [turns, setTurns] = useState<Turn[]>([])
  const [jurisdiction, setJurisdiction] = useState<Jurisdiction | ''>(''), [text, setText] = useState(''), [busy, setBusy] = useState(false), [err, setErr] = useState('')
  const [kind, setKind] = useState<'complaint' | 'application'>('complaint'), [to, setTo] = useState(''), [draft, setDraft] = useState<any>(null), [body, setBody] = useState(''), [copied, setCopied] = useState(false)
  const end = useRef<HTMLDivElement>(null)
  const inFlight = useRef(false)
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [turns, busy])
  const errorMessage = (x: unknown) => {
    if (x instanceof ApiError && x.status === 429) {
      const wait = x.retryAfterSeconds
      return wait !== undefined && wait > 0
        ? `The rights assistant is busy. Please wait ${wait} seconds, then try again.`
        : 'The rights assistant is busy right now. Please try again later.'
    }
    return x instanceof Error ? x.message : 'Something went wrong. Please try again.'
  }
  const send = async (t: string) => {
    if (!t.trim() || inFlight.current) return
    if (!jurisdiction) {
      setErr('Select a jurisdiction before asking a legal question.')
      return
    }
    inFlight.current = true
    const submitted = t.trim()
    const next: Turn[] = [...turns, { role: 'user', content: submitted }]; setTurns(next); setText(''); setBusy(true); setErr('')
    try { const r = await api('/api/rights/chat', { body: { jurisdiction, messages: next.map(x => ({ role: x.role, content: x.content })) }, timeoutMs: 75_000 }); setTurns([...next, { role: 'assistant', content: r.message, reply: r }]) }
    catch (x) { setTurns(turns); setText(submitted); setErr(errorMessage(x)) }
    finally { inFlight.current = false; setBusy(false) }
  }
  const makeDraft = async () => {
    if (inFlight.current) return
    inFlight.current = true
    setBusy(true); setErr(''); setDraft(null)
    try { const r = await api('/api/rights/draft', { body: { jurisdiction, messages: turns.map(x => ({ role: x.role, content: x.content })), draft_type: kind, recipient: to || undefined }, timeoutMs: 75_000 }); setDraft(r); setBody(r.body) }
    catch (x) { setErr(errorMessage(x)) }
    finally { inFlight.current = false; setBusy(false) }
  }
  return (
    <div className="space-y-5">
      <Notice><b>Pakistan only, for now.</b> Select the province or territory that applies. JusticeLens gives legal information, not a substitute for advice from a qualified lawyer.</Notice>
      <div className={`${card} space-y-2`}>
        <label htmlFor="rights-jurisdiction" className="text-sm font-semibold">Jurisdiction <span className="text-rose-200">*</span></label>
        <select id="rights-jurisdiction" className={input} value={jurisdiction} onChange={e => setJurisdiction(e.target.value as Jurisdiction)} required aria-label="Jurisdiction">
          <option value="">Select a province or territory</option>
          {JURISDICTIONS.map(x => <option key={x} value={x}>{x}</option>)}
        </select>
        <p className="text-xs text-sky-100/60">Federal law and law applicable to the selected jurisdiction are considered separately.</p>
      </div>
      {turns.length === 0 && <p className="text-sm text-sky-100/75">Describe what happened in your own words: what, when, who is involved, and which province you are in.</p>}
      <div className="space-y-4" aria-live="polite">
        {turns.map((t, i) => t.role === 'user'
          ? <div key={i} className="ml-auto max-w-[85%] rounded-2xl bg-[var(--accent)]/20 p-3 text-sm">{t.content}</div>
          : <div key={i} className={`${card} space-y-3 text-sm`}>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="rounded-full border border-sky-300/30 bg-sky-300/10 px-2.5 py-1">Selected jurisdiction: {t.reply.selected_jurisdiction}</span>
              {t.reply.mode === 'no_corpus' && <span className="rounded-full border border-amber-400/40 bg-amber-400/10 px-2.5 py-1">No verified source found</span>}
            </div>
            <p className="whitespace-pre-wrap">{t.content}</p>
            {t.reply.rights.length > 0 && <div><b className="text-[var(--accent)]">Rights that may apply</b><ul className="mt-1 space-y-2">{t.reply.rights.map((r: any, k: number) => <li key={k}>{r.statement}</li>)}</ul></div>}
            {Object.keys(t.reply.sources ?? {}).length > 0 && <div className="space-y-2"><b className="text-[var(--accent)]">Indexed corpus sources</b>{Object.entries(t.reply.sources).map(([label, s]: [string, any]) => <div key={label} className="rounded-xl border border-white/10 bg-black/10 p-3">
              <div className="flex flex-wrap gap-2 text-xs"><span className="rounded-full bg-sky-300/15 px-2 py-1">Indexed corpus</span><span className="rounded-full bg-white/10 px-2 py-1">{s.source_jurisdiction}</span><span className="rounded-full bg-amber-300/15 px-2 py-1">{verificationLabel(s.verification_status)}</span></div>
              <p className="mt-2 font-medium"><a className="underline" href={s.source_url} target="_blank" rel="noreferrer">{s.title}{s.section_number ? ` — ${s.section_number}` : ''}</a></p>
              <p className="text-xs text-sky-100/65">{s.official_source_name} · Amendment: {s.amendment_status || 'unverified'} · Repeal: {s.repeal_status || 'unverified'}{s.last_verification_date ? ` · Last checked: ${s.last_verification_date}` : ''}</p>
              {s.status_note && <p className="mt-1 text-xs text-amber-100/80">Source limitation: {s.status_note}</p>}
              {s.passage && <p className="mt-2 text-xs text-sky-50/80">{s.passage}</p>}
            </div>)}</div>}
            {Object.keys(t.reply.live_sources ?? {}).length > 0 && <div className="space-y-2"><b className="text-[var(--accent)]">Live evidence used in this answer</b>{Object.entries(t.reply.live_sources).map(([label, s]: [string, any]) => <div key={label} className="rounded-xl border border-violet-300/20 bg-violet-300/5 p-3">
              <div className="flex flex-wrap gap-2 text-xs"><span className="rounded-full bg-violet-300/15 px-2 py-1">Live web evidence</span><span className="rounded-full bg-amber-300/15 px-2 py-1">Unverified</span></div>
              <p className="mt-2 font-medium"><a className="underline" href={s.source_url} target="_blank" rel="noreferrer">{s.title}</a></p>
              <p className="text-xs text-sky-100/65">{s.jurisdiction} · {s.exact_provision} · Retrieved: {s.retrieval_date}</p>
              <p className="mt-2 text-xs text-sky-50/80">{s.supporting_passage}</p>
              <p className="mt-1 text-xs text-amber-100/80">Amendment and repeal status are unknown. This is not a definitive legal conclusion.</p>
            </div>)}</div>}
            {t.reply.live_research && <div className="space-y-2"><b className="text-[var(--accent)]">Live web research</b>
              {t.reply.live_research.status === 'unavailable' ? <div className="rounded-xl border border-amber-400/30 bg-amber-400/10 p-3 text-xs text-amber-100/90">
                <p>{t.reply.live_research.message}</p>
                <p className="mt-2">Use these official portals for manual research:</p>
                <ul className="mt-1 list-disc pl-5">{t.reply.live_research.official_portals?.map((p: any) => <li key={p.url}><a className="underline" href={p.url} target="_blank" rel="noreferrer">{p.name} ({p.jurisdiction})</a> — {p.capability}</li>)}</ul>
              </div> : t.reply.live_research.sources?.map((s: any, k: number) => <div key={k} className="rounded-xl border border-white/10 p-3">
                <div className="flex flex-wrap gap-2 text-xs"><span className="rounded-full bg-violet-300/15 px-2 py-1">Live web source</span><span className="rounded-full bg-white/10 px-2 py-1">{s.jurisdiction}</span><span className="rounded-full bg-amber-300/15 px-2 py-1">{verificationLabel(s.verification_status)}</span></div>
                <a className="mt-2 block underline" href={s.source_url} target="_blank" rel="noreferrer">{s.title}</a>
                <p className="mt-1 text-xs text-sky-100/65">{s.official_source_name} · Retrieved: {s.retrieval_date}</p>
                {s.exact_provision && <p className="mt-1 text-xs text-sky-50/90">Matched provision (not verified): {s.exact_provision}</p>}
                {s.supporting_passage && <p className="mt-1 text-xs text-sky-50/80">Supporting passage: {s.supporting_passage}</p>}
                {s.extraction_limit && <p className="mt-1 text-xs text-amber-100/80">Document limitation: {s.extraction_limit}</p>}
                {s.status_note && <p className="mt-1 text-xs text-amber-100/80">{s.status_note}</p>}
              </div>)}
            </div>}
            {t.reply.next_steps.length > 0 && <div><b className="text-[var(--accent)]">Practical next steps</b><ul className="mt-1 list-disc pl-5">{t.reply.next_steps.map((s: string) => <li key={s}>{s}</li>)}</ul></div>}
            {t.reply.follow_up_questions.length > 0 && <div className="flex flex-wrap gap-2">{t.reply.follow_up_questions.map((q: string) => <button key={q} className={btn2} onClick={() => setText(q + ' ')}>{q}</button>)}</div>}
          </div>)}
        {busy && <Spinner label="Thinking…" />}<div ref={end} />
      </div>
      {err && <ErrorBox msg={err} />}
      <form onSubmit={e => { e.preventDefault(); send(text) }} className="flex gap-3"><input className={input} value={text} onChange={e => setText(e.target.value)} maxLength={4000} placeholder="Type your situation or answer…" aria-label="Your message" /><button className={btn} disabled={busy || !text.trim() || !jurisdiction}>Send</button></form>
      {turns.some(t => t.role === 'user') && <section className={`${card} space-y-3`}>
        <h2 className="font-semibold">Draft a letter from this conversation</h2>
        <div className="flex flex-wrap gap-3"><select className={`${input} max-w-[10rem]`} value={kind} onChange={e => setKind(e.target.value as any)} aria-label="Draft type"><option value="complaint">Complaint</option><option value="application">Application</option></select>
          <input className={`${input} flex-1`} value={to} onChange={e => setTo(e.target.value)} placeholder="Addressed to (optional), e.g. the Station House Officer" aria-label="Recipient" /><button className={btn} disabled={busy} onClick={makeDraft}>Create draft</button></div>
        {draft && <div className="space-y-3"><h3 className="font-medium">{draft.title}</h3>
          <textarea className={`${input} min-h-[18rem] font-mono`} value={body} onChange={e => setBody(e.target.value)} aria-label="Editable draft" />
          <div className="flex flex-wrap gap-3"><button className={btn} onClick={() => { navigator.clipboard.writeText(body); setCopied(true); setTimeout(() => setCopied(false), 1500) }}>{copied ? 'Copied' : 'Copy'}</button><button className={btn2} onClick={() => saveText(body, `${kind}-draft.txt`)}>Download (.txt)</button></div>
          <Notice tone="warn"><ul className="list-disc pl-5">{draft.notes.map((n: string) => <li key={n}>{n}</li>)}</ul>Replace every [PLACEHOLDER] before sending.</Notice>
          {draft.references.length > 0 && <p className="text-xs text-sky-100/70">Sources referenced: {draft.references.map((r: any) => <a key={r.label} className="mr-2 underline" href={r.source_url} target="_blank" rel="noreferrer">{r.title}</a>)}</p>}</div>}
      </section>}
    </div>)
}
