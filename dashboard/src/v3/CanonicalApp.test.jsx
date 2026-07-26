import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

describe('Dashboard V3 canonical shell', () => {
  it('contains the required navigation and no browser business persistence', () => {
    const source = readFileSync(resolve('src/v3/CanonicalApp.jsx'), 'utf8')
    for (const label of [
      'Today',
      'Strategy Lab',
      'Projects',
      'Campaigns',
      'Content',
      'Calendar',
      'Accounts',
      'Attribution',
      'Money & Costs',
      'Knowledge',
      'Reports',
      'Infrastructure/Admin',
    ]) {
      expect(source).toContain(`label: '${label}'`)
    }
    expect(source).not.toContain('localStorage')
    expect(source).not.toContain('sessionStorage')
    expect(source).toContain('Project 360')
    expect(source).toContain('<Direction current={trend.current} previous={trend.previous} />')
    expect(source).toContain('function StaffManagement')
    expect(source).toContain('Supabase Auth UUID')
    expect(source).toContain('Usage metering и quotas')
    expect(source).toContain('Public SaaS launch')
    expect(source).toContain('заблокирован')
    expect(source).toContain('<CollapsibleCard')
    expect(source).toContain("['owner', 'admin'].includes")
  })
})
