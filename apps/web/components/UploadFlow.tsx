'use client'
import { useRef, useState } from 'react'
import { Doc, uploadDocument } from '@/lib/api'
import { btn, card, ErrorBox, Spinner } from './ui'

export default function UploadFlow({ busy, onUploaded, cta }: { busy: boolean; onUploaded: (d: Doc) => void; cta: string }) {
  const ref = useRef<HTMLInputElement>(null), [pct, setPct] = useState<number | null>(null), [err, setErr] = useState(''), [drag, setDrag] = useState(false)
  const run = async (f: File | undefined) => {
    if (!f) return; setErr(''); setPct(0)
    try { onUploaded(await uploadDocument(f, setPct)) } catch (x: any) { setErr(x.message) } finally { setPct(null) }
  }
  return (
    <div className="space-y-3">
      <div className={`${card} border-dashed text-center ${drag ? 'border-[var(--accent)]' : ''}`} onDragOver={e => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)} onDrop={e => { e.preventDefault(); setDrag(false); run(e.dataTransfer.files[0]) }}>
        <p className="text-sm text-sky-100/80">Drop a PDF, DOCX, JPG or PNG here (up to 10 MB)</p>
        <input ref={ref} type="file" hidden accept=".pdf,.docx,.jpg,.jpeg,.png" onChange={e => { run(e.target.files?.[0]); e.target.value = '' }} />
        <button className={`${btn} mt-4`} disabled={busy || pct !== null} onClick={() => ref.current?.click()}>{cta}</button>
        {pct !== null && <div className="mt-4"><div className="h-1.5 overflow-hidden rounded bg-white/10"><div className="h-full bg-[var(--accent)] transition-all" style={{ width: `${pct}%` }} /></div><p className="mt-2 text-xs text-sky-100/70">{pct < 100 ? `Uploading… ${pct}%` : 'Reading the document (OCR can take a minute)…'}</p></div>}
      </div>
      {err && <ErrorBox msg={err} />}
    </div>)
}
export { Spinner }
