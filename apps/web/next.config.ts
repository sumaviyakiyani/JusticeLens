import { existsSync } from 'fs'
import { resolve } from 'path'
// One .env at the repository root configures both halves. Only NEXT_PUBLIC_* values reach the browser bundle.
const root = resolve(process.cwd(), '../../.env')
if (existsSync(root)) process.loadEnvFile(root)
export default {
  allowedDevOrigins: ['127.0.0.1', '192.168.1.7'],
  env: { NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000' },
}
