import { readdir, readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const bundleRoot = fileURLToPath(new URL('../dist-bff/', import.meta.url))
const forbidden = [
  'agents_api_token',
  'AGENTS_API_TOKEN',
  'n8n_api_key',
  'N8N_API_KEY',
  'X-N8N-API-KEY',
  '/n8n-api',
  '88.218.121.108:5678',
  'n8n_api_......',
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
  console.error('BFF bundle contains forbidden legacy credential markers:')
  for (const violation of violations) console.error(`- ${violation}`)
  process.exitCode = 1
} else {
  console.log(`BFF bundle verified: ${assets.length} JavaScript asset(s), no legacy browser credential/control-plane markers.`)
}
