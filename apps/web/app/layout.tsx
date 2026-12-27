import type { Metadata, Viewport } from 'next'
import '@fontsource-variable/sora'
import './globals.css'
import { AuthProvider } from '@/components/auth/AuthProvider'
export const metadata: Metadata = { title: 'JusticeLens', description: 'AI legal intelligence, starting with Pakistan.' }
export const viewport: Viewport = { themeColor: '#031425' }
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body className="antialiased overflow-hidden"><AuthProvider>{children}</AuthProvider></body></html>
}
