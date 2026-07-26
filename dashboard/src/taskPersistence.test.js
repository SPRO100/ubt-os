import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import process from 'node:process'
import { describe, expect, it } from 'vitest'

const appPath = resolve(process.cwd(), 'src', 'App.jsx')
const tasksPath = resolve(
  process.cwd(),
  'src',
  'components',
  'sections',
  'Tasks.jsx',
)

describe('server-side Tasks migration boundary', () => {
  it('does not keep business task state in browser storage', async () => {
    const [app, tasks] = await Promise.all([
      readFile(appPath, 'utf8'),
      readFile(tasksPath, 'utf8'),
    ])

    expect(app).not.toContain('localStorage')
    expect(app).not.toContain('ubt_tasks')
    expect(tasks).not.toContain('localStorage')
    expect(tasks).not.toContain('ubt_tasks')
    expect(app).toContain('createWorkspaceTask')
    expect(app).toContain('approveWorkspaceTask')
    expect(app).toContain('fetchWorkspaceJobs')
  })
})
