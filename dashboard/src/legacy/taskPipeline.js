import { runAgentAPI } from '../api'

const FORMAT_MAP = {
  before: 'before_after_testimonial',
  'before-after': 'before_after_testimonial',
  'before/after': 'before_after_testimonial',
  ugc: 'ugc_reaction',
  story: 'ugc_reaction',
  article: 'seo_article',
  vsl: 'seo_article',
  quiz: 'seo_article',
  shorts: 'short_hook_problem_solution',
  carousel: 'before_after_testimonial',
}

export async function runLegacyTaskPipeline(task, onProgress) {
  const vertical = task.params?.vertical || 'nutra'
  const geo = task.params?.geo || 'US'
  const rawFormat = (task.params?.format || '').toLowerCase()
  const format = FORMAT_MAP[rawFormat] || 'before_after_testimonial'

  onProgress({ status: 'running', progress_step: 0 })
  try {
    const content = await runAgentAPI('content_creator', {
      format,
      vertical,
      geo,
    })
    const rawText = content.result || content.content || task.title
    onProgress({ progress_step: 1 })

    const humanized = await runAgentAPI('text_humanizer', {
      text: rawText,
      geo,
      vertical,
    })
    const cleanText = humanized.result || rawText
    onProgress({ progress_step: 2 })

    await runAgentAPI('compliance_gate', {
      text: cleanText,
      vertical,
      geo,
    })
    onProgress({ progress_step: 3 })

    await runAgentAPI('publer_publisher', {
      text: cleanText,
      platform: 'tiktok',
      affiliate_url: '',
      vertical,
      geo,
      dry_run: true,
    })
    onProgress({
      status: 'done',
      progress_step: 4,
      completed_at: new Date().toISOString(),
    })
  } catch (error) {
    onProgress({
      status: 'failed',
      error_summary: error.message,
    })
  }
}
