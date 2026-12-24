import type { EngineInterface, Register } from 'claude-code'

const REFRESH_MS = 5000
const RUN = 'exec python3 "$HOME/.claude/statusline.py"'

let effort: string | undefined
let savedEffort: string | undefined
let isRunning = false

function nameOf(id: string): string {
  const [, family = '', major, minor] = /claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?!\d)/.exec(id) ?? []
  return family ? family.charAt(0).toUpperCase() + family.slice(1) + ' ' + major + (minor ? '.' + minor : '') : id
}

// Hooks report the effort in use after each tool and reply; until then, and after /effort, settings have it.
async function readSavedEffort($: EngineInterface, model: string): Promise<void> {
  const { stdout } = await $.process.run(['sh', '-c', 'cat "$HOME/.claude/settings.json"'])
  const settings = JSON.parse(stdout)
  const saved = settings.modelSettings?.[model.replace(/\[.*$/, '')]?.effortLevel ?? settings.effortLevel
  if (saved !== savedEffort) {
    savedEffort = saved
    effort = saved
  }
}

async function refresh($: EngineInterface): Promise<void> {
  if (isRunning) return
  isRunning = true
  try {
    const model = await $.session.model()
    await readSavedEffort($, model).catch(() => {})
    const { rateLimits } = await $.session.usage()
    const limits = Object.fromEntries(
      rateLimits.map(w => [
        w.kind,
        { used_percentage: w.percentUsed, resets_at: w.resetsAt ? Date.parse(w.resetsAt) / 1000 : undefined },
      ]),
    )
    await $.process.run(['sh', '-c', RUN], {
      stdin: JSON.stringify({
        session_id: await $.session.id(),
        model: { id: model, display_name: nameOf(model) },
        effort: effort ? { level: effort } : undefined,
        rate_limits: limits,
      }),
      timeoutMs: 10000,
    })
  } finally {
    isRunning = false
  }
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    if (e.surface === 'terminal' && e.isInteractive) {
      const { stdout } = await $.process.run(['sh', '-c', 'echo "$TMUX_PANE"'])
      if (stdout.trim()) {
        void refresh($)
        $.clock.every(REFRESH_MS, () => void refresh($))
      }
    }
    return result
  })

  on('classic.PostToolUse', ($, e, next) => {
    if (!e.agent_id) effort = e.effort?.level
    return next(e)
  })

  on('classic.Stop', ($, e, next) => {
    effort = e.effort?.level
    return next(e)
  })
}
