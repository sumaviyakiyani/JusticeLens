'use client'
import { useState } from 'react'
import ProductFrame from '@/components/ProductFrame'
import UploadFlow from '@/components/UploadFlow'
import { btn, card, ErrorBox, Notice, Quote, Sev, Spinner } from '@/components/ui'
import { api, Doc, downloadReport } from '@/lib/api'
import { PRODUCTS } from '@/lib/products'

function Fraud() {
  const [doc, setDoc] = useState<Doc | null>(null), [res, setRes] = useState<any>(null), [id, setId] = useState(''), [busy, setBusy] = useState(false), [err, setErr] = useState('')
  const run = async (d: Doc) => {
    setDoc(d); setRes(null); setErr(''); if (d.status !== 'ready') return
    setBusy(true)
    try { const r = await api('/api/fraud/analyze', { body: { document_id: d.id }, timeoutMs: 180_000 }); setRes(r.result); setId(r.id) } catch (x: any) { setErr(x.message) } finally { setBusy(false) }
  }
  return (
    <div className="space-y-5">
      <UploadFlow busy={busy} onUploaded={run} cta="Choose a notice or letter" />
      {doc?.status === 'unreadable' && <Notice tone="warn"><b>No readable text was found.</b> {doc.warnings.join(' ')}</Notice>}
      {busy && <Spinner label="Checking the document for warning signs…" />}
      {err && <ErrorBox msg={err} />}
      {res && <>
        <Notice><b>{res.statement}</b></Notice>
        <section className={card}><h2 className="font-semibold">{res.document_type}</h2><p className="mt-2 text-sm text-sky-100/85">{res.summary}</p>
          <button className={`${btn} mt-4`} onClick={() => downloadReport(id, 'justicelens-document-check.docx').catch(x => setErr(x.message))}>Download report (.docx)</button></section>
        <section className="space-y-3"><h2 className="text-lg font-semibold">Suspicious indicators</h2>
          {res.suspicious_indicators.length === 0 && <Notice tone="ok">No warning signs were found. That does not mean the document is genuine. Verify it using the steps below.</Notice>}
          {res.suspicious_indicators.map((i: any, k: number) => (
            <article key={k} className={`${card} space-y-2`}><div className="flex flex-wrap items-center gap-3"><h3 className="font-medium">{i.title}</h3><Sev level={i.severity} /><span className="text-xs text-sky-100/50">{i.source === 'rule' ? 'Simple pattern check' : 'AI observation'}</span></div>
              <p className="text-sm text-sky-100/80">{i.explanation}</p><Quote text={i.evidence_quote} verified={i.evidence_verified} page={i.page} /></article>))}</section>
        <section className={card}><h2 className="font-semibold">Information found in the document <span className="text-xs font-normal text-amber-200">Unverified</span></h2>
          <p className="mt-1 text-xs text-sky-100/60">These items were read from the document. None has been checked against an official source.</p>
          <ul className="mt-3 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">{res.unverified_information.map((e: any, k: number) => <li key={k}><span className="text-sky-100/50">{e.type.replace('_', ' ')}: </span>{e.value}</li>)}</ul></section>
        {res.missing_information.length > 0 && <section className={card}><h3 className="font-semibold">Details a genuine official document would normally include</h3><ul className="mt-2 list-disc pl-5 text-sm text-sky-100/80">{res.missing_information.map((m: string) => <li key={m}>{m}</li>)}</ul></section>}
        <section className={card}><h2 className="font-semibold">Officially verified information</h2><p className="mt-1 text-sm text-sky-100/75">{res.verified_note}</p></section>
        <section className={card}><h2 className="font-semibold">How to verify it safely</h2><ol className="mt-2 list-decimal space-y-1 pl-5 text-sm text-sky-100/85">{res.verification_steps.map((s: string) => <li key={s}>{s}</li>)}</ol></section>
        {res.limitations.length > 0 && <Notice tone="warn"><ul className="list-disc pl-5">{res.limitations.map((l: string) => <li key={l}>{l}</li>)}</ul></Notice>}
      </>}
    </div>)
}
export default function Page() { return <ProductFrame product={PRODUCTS[2]}><Fraud /></ProductFrame> }
