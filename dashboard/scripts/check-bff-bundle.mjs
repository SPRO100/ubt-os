import { readdir, readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const bundleRoot = fileURLToPath(new URL('../dist-bff/', import.meta.url))
const forbidden = [
  'agents_api_token',
  'AGENTS_API_TOKEN',
  'WEBHOOK_SECRET',
  'WEBHOOK_SIGNATURE_V2',
  'X-Webhook-Nonce',
  'SECURITY_AUDIT_V2',
  'security_audit_events',
  'telegram_identity_bindings',
  'DOMAIN_V2',
  'workspace_members',
  'policy_versions',
  'n8n_api_key',
  'N8N_API_KEY',
  'X-N8N-API-KEY',
  '/n8n-api',
  '88.218.121.108:5678',
  'n8n_api_......',
  '/rest/v1',
  'VITE_SUPABASE_URL',
  'VITE_SUPABASE_ANON_KEY',
  'SUPABASE_ANON_KEY',
  'INTEGRATION_TOKEN_KEYRING_JSON',
  'INTEGRATION_TOKEN_ACTIVE_KEY_ID',
  'sb_publishable_',
  'ricuoztdelapexfpqsux',
  'apikey',
]

async function filesUnder(directory) {
  const entries = await readdir(directory, { withFileTypes: true })
  const nested = await Promise.all(entries.map(async entry => {
    const path = `${directory}/${entry.name}`
    return entry.isDirectory() ? filesUnder(path) : [path]
  }))
  return nested.flat()
}

const assets = (await filesUnder(bundleRoot)).filter(path => path.endsWith('.js'))
const violations = []

for (const asset of assets) {
  const source = await readFile(asset, 'utf8')
  for (const marker of forbidden) {
    if (source.includes(marker)) violations.push(`${asset}: ${marker}`)
  }
}

if (violations.length) {
  console.error('BFF bundle contains forbidden browser credential/control-plane markers:')
  for (const violation of violations) console.error(`- ${violation}`)
  process.exitCode = 1
} else {
  console.log(`BFF bundle verified: ${assets.length} JavaScript asset(s), no direct credential/control-plane markers.`)
}
