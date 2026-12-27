'use client'
export const card = 'rounded-2xl border border-white/10 bg-white/[0.04] p-5 backdrop-blur'
export const btn = 'rounded-full bg-[var(--accent)] px-5 py-2.5 text-sm font-semibold text-[#031425] transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50'
export const btn2 = 'rounded-full border border-white/20 bg-white/5 px-4 py-2 text-sm transition hover:border-[var(--accent)] disabled:opacity-50'
export const input = 'w-full rounded-xl border border-white/15 bg-[#031425]/70 px-4 py-2.5 text-sm outline-none placeholder:text-sky-100/40 focus:border-[var(--accent)]'
export const Spinner = ({ label }: { label: string }) => (
  <div role="status" className="flex items-center gap-3 text-sm text-sky-100/80"><span className="h-4 w-4 animate-spin rounded-full border-2 border-white/20 border-t-[var(--accent)]" />{label}</div>)
export const ErrorBox = ({ msg }: { msg: string }) => <div role="alert" className="rounded-xl border border-rose-400/40 bg-rose-500/10 p-4 text-sm text-rose-100">{msg}</div>
export const Notice = ({ children, tone = 'info' }: { children: React.ReactNode; tone?: 'info' | 'warn' | 'ok' }) => (
  <div className={`rounded-xl border p-4 text-sm ${tone === 'warn' ? 'border-amber-400/40 bg-amber-400/10 text-amber-100' : tone === 'ok' ? 'border-emerald-400/40 bg-emerald-400/10 text-emerald-100' : 'border-sky-300/30 bg-sky-300/10 text-sky-100'}`}>{children}</div>)
const SEV: Record<string, string> = { low: '#38bdf8', medium: '#fbbf24', high: '#fb923c' }
export const Sev = ({ level }: { level: string }) => {
  const color = SEV[level] ?? SEV.low
  const label = level in SEV ? level : 'unrated'
  return <span className="rounded-full px-2.5 py-0.5 text-xs font-semibold" style={{ background: `${color}26`, color, border: `1px solid ${color}66` }}>{label.charAt(0).toUpperCase() + label.slice(1)}</span>
}
export const Quote = ({ text, verified, page }: { text: string; verified?: boolean; page?: number | null }) => (
  <blockquote className="border-l-2 border-[var(--accent)] pl-3 text-sm italic text-sky-50/90">&ldquo;{text}&rdquo;
    <span className="not-italic text-xs text-sky-100/50"> {page ? `(page ${page})` : ''}{verified === false ? ' · could not be matched exactly to the extracted text' : ''}</span></blockquote>)
