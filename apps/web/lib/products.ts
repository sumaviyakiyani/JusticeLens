export type Product = {
  slug: string; title: string; summary: string; color: string
  pos: [number, number] // lon, lat on the world map
  planned: string[]
}
export const PRODUCTS: Product[] = [
  { slug: 'contracts', title: 'Contract Intelligence', color: '#4fd1ff', pos: [-100, 46],
    summary: 'Upload a contract and see which clauses are risky, unfair or unclear.',
    planned: ['PDF, DOCX and scanned-image upload with OCR', 'Clause risk levels from Low to High, with the original text as evidence', 'Plain-language explanations and alternative wording', 'Exportable analysis report'] },
  { slug: 'rights', title: 'Know Your Rights', color: '#38bdf8', pos: [20, 8],
    summary: 'Describe your problem in plain words and learn which rights may apply.',
    planned: ['Guided intake with follow-up questions', 'Answers grounded in verified Pakistani legal sources', 'Practical next steps with citations and official links', 'Editable complaint and application drafts'] },
  { slug: 'fraud', title: 'Legal Fraud Detection', color: '#2dd4bf', pos: [-62, -18],
    summary: 'Check a legal notice or summons for warning signs before you act on it.',
    planned: ['OCR extraction of names, dates, case numbers and authorities', 'Inconsistencies and suspicious payment requests, listed separately from verified facts', 'Official verification channels', 'Safe next steps'] },
  { slug: 'cases', title: 'Case Law Research', color: '#818cf8', pos: [108, 38],
    summary: 'Search court judgments with natural-language questions.',
    planned: ['Semantic search over judgments in the connected database', 'Relevant passages with court, title, date and citation', 'Court and date filters', 'Links to the original judgment source'] },
]
