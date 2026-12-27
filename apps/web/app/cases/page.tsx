'use client'

import { useEffect, useState } from 'react'
import ProductFrame from '@/components/ProductFrame'
import { btn, btn2, card, ErrorBox, input, Notice, Spinner } from '@/components/ui'
import { api } from '@/lib/api'
import { PRODUCTS } from '@/lib/products'

type CorpusStatus = {
  judgments: number
  judgment_chunks: number
  coverage_note: string
}

type CaseFilters = {
  courts: string[]
  date_range: { earliest: string | null; latest: string | null }
}

type Passage = { text: string; score: number }

type SearchResult = {
  judgment_id: string
  title: string
  court: string
  citation: string | null
  decided_on: string | null
  source_url: string
  score: number
  passages: Passage[]
  why_relevant?: string
}

type SearchResponse = {
  corpus_empty: boolean
  results: SearchResult[]
  message?: string
  note?: string | null
}

type JudgmentDetail = {
  id: string
  jurisdiction: string
  title: string
  court: string
  citation: string | null
  decided_on: string | null
  source_url: string
  passages_indexed: number
}

const EXAMPLE_QUESTIONS = [
  'When can a court order specific performance of an agreement?',
  'How are damages assessed for breach of contract?',
  'What evidence supports recovery of money under an agreement?',
]

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : 'The request could not be completed.'
}

function Cases() {
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState<CorpusStatus | null>(null)
  const [filters, setFilters] = useState<CaseFilters | null>(null)
  const [loadingStatus, setLoadingStatus] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [court, setCourt] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [response, setResponse] = useState<SearchResponse | null>(null)
  const [searchError, setSearchError] = useState('')
  const [busy, setBusy] = useState(false)
  const [detail, setDetail] = useState<{ result: SearchResult; record: JudgmentDetail } | null>(null)
  const [detailError, setDetailError] = useState('')
  const [detailErrorId, setDetailErrorId] = useState('')
  const [detailBusy, setDetailBusy] = useState('')

  useEffect(() => {
    let active = true
    Promise.all([
      api<CorpusStatus>('/api/legal/status?jurisdiction=PK'),
      api<CaseFilters>('/api/cases/filters'),
    ]).then(([corpusStatus, availableFilters]) => {
      if (!active) return
      setStatus(corpusStatus)
      setFilters(availableFilters)
    }).catch(error => {
      if (active) setLoadError(messageOf(error))
    }).finally(() => {
      if (active) setLoadingStatus(false)
    })
    return () => { active = false }
  }, [])

  const search = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setSearchError('')
    setResponse(null)
    setDetail(null)
    setDetailError('')
    try {
      setResponse(await api<SearchResponse>('/api/cases/search', {
        timeoutMs: 90_000,
        body: {
          query,
          court: court || null,
          date_from: dateFrom || null,
          date_to: dateTo || null,
        },
      }))
    } catch (error) {
      setSearchError(messageOf(error))
    } finally {
      setBusy(false)
    }
  }

  const openDetails = async (result: SearchResult) => {
    if (detail?.result.judgment_id === result.judgment_id) {
      setDetail(null)
      return
    }
    setDetailBusy(result.judgment_id)
    setDetailError('')
    setDetailErrorId(result.judgment_id)
    try {
      const record = await api<JudgmentDetail>(`/api/cases/${result.judgment_id}`)
      setDetail({ result, record })
    } catch (error) {
      setDetailError(messageOf(error))
    } finally {
      setDetailBusy('')
    }
  }

  const noCorpus = status?.judgments === 0

  return (
    <div className="space-y-5">
      {loadingStatus && <Spinner label="Checking the Pakistan judgment corpus…" />}
      {loadError && <ErrorBox msg={loadError} />}

      {status && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-sky-100/65">
          <span>{status.judgments} authorized judgment(s) · {status.judgment_chunks} passage(s) indexed for Pakistan</span>
          <span>{status.coverage_note}</span>
        </div>
      )}

      {noCorpus && (
        <>
          <Notice tone="warn">
            <b>Search is unavailable because no authorized judgments are indexed.</b> An administrator must verify
            reuse permission, check the judgment record, and ingest its text before it can appear in search.
            Official-site availability alone is not permission.
          </Notice>
          <section className={`${card} space-y-2`} aria-label="Pending judgment research lead">
            <p className="text-xs font-semibold uppercase tracking-wide text-amber-200">Research lead · pending review · not indexed</p>
            <h2 className="font-semibold">Lahore High Court — Regular Second Appeal 1458244.225-12</h2>
            <p className="text-sm text-sky-100/70">
              The court listing names Muhammad Akram v. Mst. Shahnaz Bibi and mentions specific performance.
              Its decision date and citation have not been verified, and reuse permission has not been documented.
              The judgment text has not been downloaded and is not searchable.
            </p>
            <a
              className="inline-block text-sm underline underline-offset-4"
              href="https://data.lhc.gov.pk/reported_judgments/judgments_approved_for_reporting"
              target="_blank"
              rel="noreferrer"
            >
              Review the Lahore High Court reported-judgments index
            </a>
          </section>
        </>
      )}

      <form onSubmit={search} className={`${card} space-y-4`}>
        <label className="block text-sm font-medium" htmlFor="case-query">Research question</label>
        <textarea
          id="case-query"
          className={`${input} min-h-28 resize-y`}
          value={query}
          onChange={event => setQuery(event.target.value)}
          minLength={3}
          maxLength={1000}
          required
          placeholder="Describe the legal issue in your own words…"
        />

        <div className="grid gap-3 sm:grid-cols-3">
          <label className="block text-xs text-sky-100/70">
            Court
            <select className={`${input} mt-1`} value={court} onChange={event => setCourt(event.target.value)}>
              <option value="">All courts</option>
              {filters?.courts.map(name => <option key={name} value={name}>{name}</option>)}
            </select>
          </label>
          <label className="block text-xs text-sky-100/70">
            Decision date from
            <input
              className={`${input} mt-1`}
              type="date"
              value={dateFrom}
              min={filters?.date_range.earliest ?? undefined}
              max={dateTo || filters?.date_range.latest || undefined}
              onChange={event => setDateFrom(event.target.value)}
            />
          </label>
          <label className="block text-xs text-sky-100/70">
            Decision date to
            <input
              className={`${input} mt-1`}
              type="date"
              value={dateTo}
              min={dateFrom || filters?.date_range.earliest || undefined}
              max={filters?.date_range.latest ?? undefined}
              onChange={event => setDateTo(event.target.value)}
            />
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button className={btn} disabled={busy || loadingStatus || !status || noCorpus}>
            {busy ? 'Searching…' : 'Search judgments'}
          </button>
          <button
            className={btn2}
            type="button"
            onClick={() => { setCourt(''); setDateFrom(''); setDateTo('') }}
          >
            Clear filters
          </button>
        </div>
      </form>

      <section aria-labelledby="example-questions">
        <h2 id="example-questions" className="mb-2 text-sm font-semibold text-sky-100/80">Example research questions</h2>
        <div className="flex flex-wrap gap-2">
          {EXAMPLE_QUESTIONS.map(example => (
            <button key={example} type="button" className={btn2} onClick={() => setQuery(example)}>
              {example}
            </button>
          ))}
        </div>
      </section>

      {busy && <Spinner label="Finding passages in authorized judgments…" />}
      {searchError && <ErrorBox msg={searchError} />}
      {response?.note && <Notice tone="warn">{response.note}</Notice>}
      {response?.corpus_empty && <Notice tone="warn">{response.message ?? 'No authorized judgment corpus is available.'}</Notice>}
      {response && !response.corpus_empty && response.results.length === 0 && (
        <Notice>No indexed judgment matched this question and filter combination. Try another question or broaden the filters.</Notice>
      )}

      {response?.results.map(result => (
        <article key={result.judgment_id} className={`${card} space-y-4`}>
          <header>
            <h2 className="text-lg font-semibold">{result.title}</h2>
            <p className="mt-1 text-sm text-sky-100/70">
              {result.court}
              {result.decided_on ? ` · ${result.decided_on}` : ' · Decision date not recorded'}
              {result.citation ? ` · ${result.citation}` : ' · Citation not recorded'}
            </p>
          </header>

          {result.why_relevant && (
            <aside className="rounded-xl border border-indigo-300/25 bg-indigo-400/10 p-4 text-sm">
              <p className="mb-1 font-semibold text-indigo-100">AI-generated relevance explanation</p>
              <p className="text-sky-50/85">{result.why_relevant}</p>
              <p className="mt-2 text-xs text-sky-100/55">This is an AI explanation, not the court&apos;s reasoning.</p>
            </aside>
          )}

          {result.passages[0] && (
            <blockquote className="border-l-2 border-[var(--accent)] pl-3 text-sm text-sky-50/85">
              <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-sky-100/55">Retrieved judgment passage</span>
              {result.passages[0].text.length > 700 ? `${result.passages[0].text.slice(0, 700)}…` : result.passages[0].text}
            </blockquote>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-sky-100/60">
            <span>Semantic similarity {result.score.toFixed(3)} · similarity is not proof of legal authority</span>
            <button
              className="underline underline-offset-4"
              type="button"
              aria-expanded={detail?.result.judgment_id === result.judgment_id}
              onClick={() => openDetails(result)}
              disabled={detailBusy === result.judgment_id}
            >
              {detailBusy === result.judgment_id
                ? 'Loading details…'
                : detail?.result.judgment_id === result.judgment_id
                  ? 'Hide case details'
                  : 'View case details'}
            </button>
          </div>

          {detail?.result.judgment_id === result.judgment_id && (
            <section className="space-y-4 border-t border-white/10 pt-4" aria-label="Judgment details">
              <h3 className="font-semibold">Case details</h3>
              <dl className="grid gap-3 text-sm sm:grid-cols-2">
                <div><dt className="text-xs text-sky-100/55">Case title</dt><dd>{detail.record.title}</dd></div>
                <div><dt className="text-xs text-sky-100/55">Court</dt><dd>{detail.record.court}</dd></div>
                <div><dt className="text-xs text-sky-100/55">Citation</dt><dd>{detail.record.citation ?? 'Not recorded'}</dd></div>
                <div><dt className="text-xs text-sky-100/55">Decision date</dt><dd>{detail.record.decided_on ?? 'Not recorded'}</dd></div>
                <div><dt className="text-xs text-sky-100/55">Jurisdiction</dt><dd>{detail.record.jurisdiction}</dd></div>
                <div><dt className="text-xs text-sky-100/55">Indexed passages</dt><dd>{detail.record.passages_indexed}</dd></div>
              </dl>
              <div>
                <h4 className="mb-2 text-sm font-semibold">Relevant retrieved passages</h4>
                <div className="space-y-3">
                  {result.passages.map((passage, index) => (
                    <blockquote key={`${result.judgment_id}-${index}`} className="border-l-2 border-white/20 pl-3 text-sm text-sky-50/85">
                      {passage.text}
                    </blockquote>
                  ))}
                </div>
              </div>
              <div className="rounded-xl bg-white/[0.03] p-3 text-sm">
                <h4 className="font-semibold">Source information</h4>
                <a className="mt-1 inline-block break-all underline" href={detail.record.source_url} target="_blank" rel="noreferrer">
                  Open original court source
                </a>
                <p className="mt-2 text-xs text-sky-100/55">Verify the original judgment before relying on a retrieved passage.</p>
              </div>
            </section>
          )}
          {detailError && detailErrorId === result.judgment_id && <ErrorBox msg={detailError} />}
        </article>
      ))}

      <Notice>
        Results are limited to this installation&apos;s authorized Pakistan corpus. Semantic similarity only ranks passages;
        it does not establish that a judgment applies, remains good law, or represents complete Pakistani case law.
        Read the original judgment and seek qualified legal advice.
      </Notice>
    </div>
  )
}

export default function Page() {
  return <ProductFrame product={PRODUCTS[3]}><Cases /></ProductFrame>
}
