/**
 * testOnlyFixtures.js exists for tests (and the throwaway screenshot
 * harness, never committed) only. If a production entry point ever imports
 * it -- directly or by re-export -- seeded numbers would render on a real
 * screen indistinguishably from a live read. This pins the source of the
 * two files that actually reach a production bundle: main.jsx (the real
 * app entry) and V4Root.jsx (the canonical-client wiring Today and every
 * other V4 section render through).
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

// Matches an actual ES import of the fixture module, not the word appearing
// in a comment explaining why it must not be imported -- CanonicalV4App.jsx
// documents the invariant this file pins, and that documentation should not
// itself trip the guard.
const IMPORTS_FIXTURE = /from\s+['"][^'"]*testOnlyFixtures['"]/

describe('Dashboard V4: no test-fixture leak into production entry points', () => {
  it('main.jsx never imports testOnlyFixtures', () => {
    const source = readFileSync(resolve('src/main.jsx'), 'utf8')
    expect(source).not.toMatch(IMPORTS_FIXTURE)
  })

  it('V4Root.jsx never imports testOnlyFixtures', () => {
    const source = readFileSync(resolve('src/v4/V4Root.jsx'), 'utf8')
    expect(source).not.toMatch(IMPORTS_FIXTURE)
  })

  it('CanonicalV4App.jsx never imports testOnlyFixtures -- demoData is derived from isTestOnly flags, not seeded by default', () => {
    const source = readFileSync(resolve('src/v4/CanonicalV4App.jsx'), 'utf8')
    expect(source).not.toMatch(IMPORTS_FIXTURE)
  })
})
