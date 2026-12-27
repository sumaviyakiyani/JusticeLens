'use client'
import { useState } from 'react'
import ProductFrame from '@/components/ProductFrame'
import UploadFlow from '@/components/UploadFlow'
import { btn, btn2, card, ErrorBox, input, Notice, Quote, Sev, Spinner } from '@/components/ui'
import { api, Doc, downloadReport } from '@/lib/api'
import { PRODUCTS } from '@/lib/products'

function Contracts() {
  const [doc, setDoc] = useState<Doc | null>(null), [res, setRes] = useState<any>(null), [id, setId] = useState(''), [busy, setBusy] = useState(false), [err, setErr] = useState(''), [dl, setDl] = useState('')
  const analyze = async (d: Doc) => {
    setDoc(d); setRes(null); setErr(''); setDl('')
    if (d.status !== 'ready') return
    setBusy(true)
    try { const r = await api('/api/contracts/analyze', { body: { document_id: d.id }, timeoutMs: 180_000 }); setRes(r.result); setId(r.id) } catch (x: any) { setErr(x.message) } finally { setBusy(false) }
  }
  const remove = async () => { if (doc) { await api(`/api/documents/${doc.id}`, { method: 'DELETE' }); setDoc(null); setRes(null) } }
  return (
    <div className="space-y-5">
      <UploadFlow busy={busy} onUploaded={analyze} cta="Choose a contract" />
      {doc && <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-sky-100/80"><span>{doc.filename} · {doc.page_count} page(s){doc.ocr_used ? ' · read with OCR' : ''}</span><button className="underline underline-offset-4" onClick={remove}>Delete this document</button></div>}
      {doc?.status === 'unreadable' && <Notice tone="warn"><b>No readable text was found.</b> {doc.warnings.join(' ')} Try a clearer scan or the original file.</Notice>}
      {busy && <Spinner label="Analysing clauses with AI. This may take up to three minutes; a timeout will be reported so you can retry." />}
      {err && <ErrorBox msg={err} />}
      {res && <>
        <section className={card}>
          <div className="flex flex-wrap items-center gap-3"><h2 className="text-lg font-semibold">Overall risk</h2><Sev level={res.overall_risk} /></div>
          <p className="mt-3 text-sm text-sky-100/85">{res.summary}</p>
          <p className="mt-2 text-sm text-sky-100/70">{res.overall_rationale}</p>
          <div className="mt-4 flex gap-3"><button className={btn} disabled={!!dl} onClick={() => { setDl('busy'); downloadReport(id, 'justicelens-contract-report.docx').catch(x => setErr(x.message)).finally(() => setDl('')) }}>{dl ? 'Preparing…' : 'Download report (.docx)'}</button></div>
        </section>
        {res.limitations?.length > 0 && <Notice tone="warn"><b>Limits of this analysis</b><ul className="mt-1 list-disc pl-5">{res.limitations.map((l: string) => <li key={l}>{l}</li>)}</ul></Notice>}
        {res.clauses.length === 0 && <Notice tone="warn">No clear risk was verified in the checked text. This does not mean the contract is safe.</Notice>}
        {res.clauses.map((c: any, i: number) => (
          <article key={i} className={`${card} space-y-3`}>
            <div className="flex flex-wrap items-center gap-3"><h3 className="font-semibold">{c.title}</h3><Sev level={c.severity} /></div>
            <p className="text-sm text-sky-100/85"><b>What is the problem?</b> {c.explanation}</p>
            <p className="text-sm text-[var(--accent)]"><b>What should I clarify?</b> {c.suggested_wording}</p>
            <p className="text-xs font-semibold text-sky-100/70">Exact contract quote{c.page ? ` · page ${c.page}` : ''}</p>
            <Quote text={c.evidence_quote} verified={c.evidence_verified} page={c.page} />
            {c.not_specified && <p className="text-sm text-sky-100/80"><b>Missing detail:</b> {c.not_specified}</p>}
          </article>))}
        {res.missing_or_unclear?.length > 0 && <section className={card}><h3 className="font-semibold">Missing or unclear</h3><ul className="mt-2 list-disc pl-5 text-sm text-sky-100/80">{res.missing_or_unclear.map((m: string) => <li key={m}>{m}</li>)}</ul></section>}
        <footer className="border-t border-white/10 pt-3 text-xs text-sky-100/55">JusticeLens explains contract wording for general information. It does not provide legal advice or compare the contract with any country's laws.</footer>
      </>}
    </div>)
}
export default function Page() { return <ProductFrame product={PRODUCTS[0]}><Contracts /></ProductFrame> }
