import { readdir, readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

// Distinctive strings from testOnlyFixtures.js -- if any of these reach the
// default production bundle, seeded demo data would be reachable by a real
// user, indistinguishable from a live read. Vite's tree-shaking already
// excludes testOnlyFixtures.js because no production entry point imports it
// (see no-fixture-leak.test.js for the source-level guard); this checks the
// built artifact itself, the same way check-bff-bundle.mjs guards its own
// bundle for a different leak.
const bundleRoot = fileURLToPath(new URL('../dist/', import.meta.url))
const forbidden = [
  'testOnlyFixtures',
  'testOnlyDashboard',
  'Тестовая рекомендация по распределению публикаций',
  'test-only-owner',
  'action-test-1',
]

async function filesUnder(directory) {
  const entries = await readdir(directory, { withFileTypes: true })
  const nested = await Promise.all(
    entries.map(async entry => {
      const path = `${directory}/${entry.name}`
      return entry.isDirectory() ? filesUnder(path) : [path]
    }),
  )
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
  console.error('Production bundle contains seeded test-fixture markers:')
  for (const violation of violations) console.error(`- ${violation}`)
  process.exitCode = 1
} else {
  console.log(`V4 bundle verified: ${assets.length} JavaScript asset(s), no test-fixture markers.`)
}
