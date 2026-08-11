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

  it('gives approve/revise/reject a visible keyboard-focus outline, keyed off :focus-visible not :focus', () => {
    const match = source.match(
      /\.v4-nav__item:focus-visible,\s*\n\.v4-decision:focus-visible,[\s\S]*?\{([\s\S]*?)\}/,
    )
    expect(match).toBeTruthy()
    expect(match[1]).toContain('outline: 2px solid var(--v4-accent)')
    expect(match[1]).not.toContain('outline: none')
    // A plain (non -visible) :focus rule for .v4-decision would apply the
    // ring on every mouse click too, not only real keyboard focus.
    expect(source).not.toMatch(/^\.v4-decision:focus\s*[,{]/m)
  })
})

describe('Dashboard V4 CSS: clean-ready success indicator', () => {
  it('scopes the checkmark to .v4-state--clean, not every data-state="ready" element', () => {
    expect(source).toContain('.v4-state--clean::before {')
    expect(source).not.toContain("data-state='ready']::before")
  })
})

describe('Dashboard V4 CSS: per-section accent hues stay in the cool blue/violet/cyan family', () => {
  it('never uses the warm warning/danger hue family as a section primary accent', () => {
    const match = source.match(/\/\* Each workspace area gets a restrained accent[\s\S]*?\n\n/)
    expect(match).toBeTruthy()
    const block = match[0]
    // approvals and accounts previously used amber (#f0b35a) and orange (#ff9a72) --
    // the same warm family as --v4-warn/--v4-danger. The design direction reserves
    // warm orange/red for warnings only, never as a section's own brand accent.
    expect(block).not.toContain('#f0b35a')
    expect(block).not.toContain('#ff9a72')
    expect(block).toContain("[data-section='approvals'] { --v4-accent: #6fb6ff")
    expect(block).toContain("[data-section='accounts'] { --v4-accent: #8f7cf0")
  })
})

describe('Dashboard V4 CSS: Today/Orchestrator redesign', () => {
  it('lays the brief, side column and bottom row out as a named grid, collapsing to one column under 60rem', () => {
    expect(source).toContain(".v4-today {")
    expect(source).toContain("grid-template-areas: 'brief side' 'bottom bottom';")
    const narrow = source.match(/@media \(max-width: 60rem\) \{([\s\S]*?)\n\}/)
    expect(narrow).toBeTruthy()
    expect(narrow[1]).toContain('.v4-today {')
  })

  it('keeps the confidence gauge in the neutral accent color, never green/amber/red', () => {
    const match = source.match(/\.v4-gauge__value \{([\s\S]*?)\}/)
    expect(match).toBeTruthy()
    expect(match[1]).toContain('var(--v4-accent)')
    expect(match[1]).not.toContain('--v4-ok')
    expect(match[1]).not.toContain('--v4-warn')
    expect(match[1]).not.toContain('--v4-danger')
  })

  it("colors alerts_core's own 'critical'/'warning' severities the same as the risk taxonomy's 'high'/'medium'", () => {
    expect(source).toContain("data-severity='critical']")
    expect(source).toContain("data-severity='warning']")
  })
})

describe('Dashboard V4 CSS: full-bleed desktop composition', () => {
  it('fixes the sidebar at ~205px rather than a fluid minmax that can grow', () => {
    expect(source).toContain('grid-template-columns: 205px minmax(0, 1fr);')
  })

  it('fixes the side column near 390px and lets the brief claim the rest', () => {
    const match = source.match(/\.v4-today \{([\s\S]*?)\}/)
    expect(match).toBeTruthy()
    expect(match[1]).toContain('minmax(0, 1fr) 390px')
  })

  it('keeps the main content unconstrained by a max-width cap', () => {
    const match = source.match(/\.v4-main \{([\s\S]*?)\}/)
    expect(match).toBeTruthy()
    expect(match[1]).not.toContain('min(100%')
  })

  it('compacts the per-card test-only banner to an inline pill, not a full-width block', () => {
    const match = source.match(/\.v4-state__test-only \{([\s\S]*?)\}/)
    expect(match).toBeTruthy()
    expect(match[1]).toContain('inline-flex')
  })

  it('defines a compact demo-data pill for the context bar', () => {
    expect(source).toContain('.v4-pill--demo {')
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
