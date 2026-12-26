import type { EngineInterface, Register, Timer } from 'claude-code'

// ClaudePulse.ttf holds one frame per character from here.
const FIRST = 0xe110
const FRAMES = 12
const FRAME_MS = 100

const GLOW = 3
const GLOW_MS = 200
// Claude Code recolors the word after this long: deeper when thinking, pink when the
// reply has stalled. Only the first can be told from here, so the rest is left to it.
const RECOLOR_MS = 15_000

// Only iTerm2 is set up to draw the font; anywhere else the logo would be a box.
const TERMINAL =
  'if [ -n "$TMUX" ]; then tmux display-message -p -t "$TMUX_PANE" "#{client_termtype}"; else echo "$TERM_PROGRAM"; fi'

let hasFont = false

async function checkTerminal($: EngineInterface): Promise<void> {
  const { stdout } = await $.process.run(['sh', '-c', TERMINAL])
  hasFont = stdout.startsWith('iTerm')
}

export const register: Register = on => {
  let frame = 0
  let drawnAt = 0
  let timer: Timer | null = null
  let mode = ''
  let modeSince = 0

  on('session.start', async ($, e, next) => {
    void checkTerminal($)
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    mode = ''
    void checkTerminal($)
    return next(e)
  })

  on('ui.render', { component: 'Spinner' }, async ($, e, next) => {
    const line = await next(e)

    if (e.surface !== 'terminal') {
      return line
    }

    drawnAt = await $.clock.now()
    if (e.props.mode !== mode) {
      mode = e.props.mode
      modeSince = drawnAt
    }
    timer ??= $.clock.every(FRAME_MS, async () => {
      if ((await $.clock.now()) - drawnAt > 1000) {
        timer?.cancel()
        timer = null
        return
      }
      frame = (frame + 1) % FRAMES
      $.ui.invalidate('ui.render')
    })

    const { Box, Text } = $.ui.resolve(e)

    const isLate = drawnAt - modeSince >= RECOLOR_MS
    const drawsWord =
      e.props.message === null && (!isLate || mode === 'thinking' || mode === 'tool-use')
    const color = isLate && mode === 'thinking' ? 'warning' : 'claude'
    const letters = [...(e.props.word + e.props.suffix)]
    const cycle = letters.length + GLOW
    const start = letters.length - 1 - (Math.floor(drawnAt / GLOW_MS) % cycle)
    const before = letters.slice(0, Math.max(0, start)).join('')
    const glow = letters.slice(Math.max(0, start), Math.max(0, start + GLOW)).join('')
    const after = letters.slice(Math.max(0, start + GLOW)).join('')

    return (
      <Box flexDirection="column">
        {line}
        {/* The line starts with a blank row; the icon is the first cell of the next. */}
        {hasFont && (
          <Box position="absolute" top={1} left={0}>
            <Text color="claude">{String.fromCodePoint(FIRST + frame)}</Text>
          </Box>
        )}
        {drawsWord && (
          <Box position="absolute" top={1} left={2}>
            <Text wrap="truncate">
              <Text color={color}>{before}</Text>
              <Text color={`${color}Shimmer`}>{glow}</Text>
              <Text color={color}>{after}</Text>
            </Text>
          </Box>
        )}
      </Box>
    )
  })
}
