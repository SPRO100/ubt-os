/**
 * Static regression checks for dashboard/src/v4/v4.css.
 *
 * jsdom does not apply real stylesheets, so `:focus-visible` matching and
 * `@media (prefers-contrast: more)` cannot be exercised by rendering a
 * component -- there is no computed style to assert on. These pin the raw
 * source instead, the same pattern already used for
 * src/v3/CanonicalApp.test.jsx: a future edit that reverts the fix (e.g.
 * swapping `:focus-visible` back to `:focus`, or dropping the high-contrast
 * token overrides) fails this test rather than drifting unnoticed.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const source = readFileSync(resolve('src/v4/v4.css'), 'utf8')

describe('Dashboard V4 CSS: focus indicator', () => {
  it('keys the thread-input and switcher accent ring off :focus-visible, not :focus', () => {
    expect(source).toContain('.v4-thread__input:focus-visible,\n.v4-switcher:focus-visible {')
    // a plain (non -visible) :focus rule for these two would silently
    // reintroduce the regression: a mouse click loses the native outline
    // and gets only a faint box-shadow instead.
    expect(source).not.toMatch(/\.v4-thread__input:focus\s*,/)
    expect(source).not.toMatch(/^\.v4-switcher:focus\s*[,{]/m)
  })

  it('gives the thread input the same solid keyboard-focus outline as the other controls', () => {
    expect(source).toMatch(/\.v4-thread__input:focus-visible,\s*\n\.v4-thread__send:focus-visible \{/)
  })
})

describe('Dashboard V4 CSS: clean-ready success indicator', () => {
  it('scopes the checkmark to .v4-state--clean, not every data-state="ready" element', () => {
    expect(source).toContain('.v4-state--clean::before {')
    expect(source).not.toContain("data-state='ready']::before")
  })
})

describe('Dashboard V4 CSS: prefers-contrast: more', () => {
  it('strengthens the new focus ring and state-icon tokens, not only the pre-existing border/muted tokens', () => {
    const match = source.match(/@media \(prefers-contrast: more\) \{([\s\S]*)\}\s*$/)
    expect(match).toBeTruthy()
    const block = match[1]
    expect(block).toContain('--v4-focus:')
    expect(block).toContain('.v4-state--clean::before')
    expect(block).toContain("data-state='unavailable']::before")
    expect(block).toContain("data-state='partial']::before")
  })
})
