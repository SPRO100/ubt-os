/**
 * Honest-state presentation regression tests.
 *
 * These pin the exact defect found in review of PR #130: a success
 * checkmark that could render next to a "not real data" / uncertainty
 * notice, reading as a false live confirmation. Only a genuinely clean
 * ready render (no testOnly banner, no named uncertainty) may ever carry
 * the `.v4-state--clean` / `data-clean="true"` marker the checkmark CSS
 * keys off; every other state -- including a ready one that also carries
 * testOnly or uncertainty -- must never carry it.
 */
import { render } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { DataState } from './contracts'
import { Envelope } from './states'

describe('StateBlock / Envelope success signalling', () => {
  it('marks a genuinely clean ready read as clean and renders its content', () => {
    const value = { state: DataState.READY, data: null, uncertainty: [], reason: null, isTestOnly: false }
    const { container, getByText } = render(<Envelope value={value}>{() => <p>real content</p>}</Envelope>)

    const clean = container.querySelector('.v4-state--clean')
    expect(clean).toBeTruthy()
    expect(clean.getAttribute('data-clean')).toBe('true')
    expect(clean.getAttribute('data-state')).toBe('ready')
    expect(getByText('real content')).toBeTruthy()
  })

  it('does not mark a test-only ready read as clean, even though the state is ready', () => {
    const value = { state: DataState.READY, data: null, uncertainty: [], reason: null, isTestOnly: true }
    const { container, getByText } = render(<Envelope value={value}>{() => <p>seeded content</p>}</Envelope>)

    expect(container.querySelector('.v4-state--clean')).toBeFalsy()
    expect(container.querySelector('[data-clean="true"]')).toBeFalsy()
    expect(getByText('seeded content')).toBeTruthy()
  })

  it('renders a seeded-but-otherwise-fine ready read as quiet: no checkmark, no per-card banner, but never claimed clean either', () => {
    const value = { state: DataState.READY, data: null, uncertainty: [], reason: null, isTestOnly: true }
    const { container, queryByText, getByText } = render(<Envelope value={value}>{() => <p>seeded content</p>}</Envelope>)

    const quiet = container.querySelector('.v4-state--quiet')
    expect(quiet).toBeTruthy()
    expect(quiet.getAttribute('data-test-only-quiet')).toBe('true')
    expect(quiet.getAttribute('data-state')).toBe('ready')
    // no repeated per-card "seeded data" banner -- that signal lives once in
    // the context bar (Shell.jsx) -- but also no checkmark: quiet must never
    // be mistaken for verified-clean.
    expect(queryByText('Тестовые данные — не боевые показатели')).toBeNull()
    expect(container.querySelector('.v4-state--clean')).toBeFalsy()
    expect(getByText('seeded content')).toBeTruthy()
  })

  it('keeps the full banner for a test-only ready read that also carries real uncertainty', () => {
    const value = {
      state: DataState.READY,
      data: null,
      uncertainty: ['mixed_currency_requires_exchange_rate'],
      reason: null,
      isTestOnly: true,
    }
    const { container, getByText } = render(<Envelope value={value}>{() => <p>seeded uncertain content</p>}</Envelope>)

    // seeded-and-fine is quiet; seeded-with-an-unresolved-caveat is not the
    // same claim, so it keeps the full treatment -- both the uncertainty and
    // the test-only banner stay visible.
    expect(container.querySelector('.v4-state--quiet')).toBeFalsy()
    expect(container.querySelector('.v4-state--clean')).toBeFalsy()
    expect(getByText('mixed_currency_requires_exchange_rate')).toBeTruthy()
    expect(getByText('Тестовые данные — не боевые показатели')).toBeTruthy()
    expect(getByText('seeded uncertain content')).toBeTruthy()
  })

  it('does not mark an uncertain ready read as clean', () => {
    const value = {
      state: DataState.READY,
      data: null,
      uncertainty: ['mixed_currency'],
      reason: null,
      isTestOnly: false,
    }
    const { container, getByText } = render(<Envelope value={value}>{() => <p>uncertain content</p>}</Envelope>)

    expect(container.querySelector('.v4-state--clean')).toBeFalsy()
    expect(container.querySelector('[data-clean="true"]')).toBeFalsy()
    expect(getByText('mixed_currency')).toBeTruthy()
    expect(getByText('uncertain content')).toBeTruthy()
  })

  it('never marks a non-ready state as clean', () => {
    for (const state of [DataState.LOADING, DataState.PARTIAL, DataState.STALE, DataState.UNAVAILABLE, DataState.ERROR]) {
      const value = { state, data: null, uncertainty: [], reason: 'because', isTestOnly: false }
      const { container, unmount } = render(<Envelope value={value} />)
      expect(container.querySelector('.v4-state--clean')).toBeFalsy()
      expect(container.querySelector('[data-clean="true"]')).toBeFalsy()
      unmount()
    }
  })

  it('renders nothing at all (loading) when the envelope has not arrived yet, and that is not clean either', () => {
    const { container } = render(<Envelope value={null} />)
    expect(container.querySelector('.v4-state--clean')).toBeFalsy()
    expect(container.querySelector('.v4-state[data-state="loading"]')).toBeTruthy()
  })

  it('never calls a function child for a non-ready state -- `data` is null there, and a render-prop that destructures it immediately must not crash', () => {
    const spy = vi.fn(() => <p>should never render</p>)
    for (const state of [DataState.LOADING, DataState.UNAVAILABLE, DataState.ERROR]) {
      const value = state === DataState.LOADING ? null : { state, data: null, uncertainty: [], reason: 'because' }
      const { unmount } = render(<Envelope value={value}>{spy}</Envelope>)
      unmount()
    }
    expect(spy).not.toHaveBeenCalled()
  })

  it('does call the function child, with the real data, once the envelope is ready', () => {
    const spy = vi.fn(() => <p>shown</p>)
    const value = { state: DataState.READY, data: { hello: 'world' }, uncertainty: [] }
    render(<Envelope value={value}>{spy}</Envelope>)
    expect(spy).toHaveBeenCalledWith({ hello: 'world' })
  })
})
