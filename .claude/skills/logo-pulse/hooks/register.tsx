import type { EngineInterface, Register, Timer } from 'claude-code'

// ClaudePulse.ttf holds one frame per character from here.
const FIRST = 0xe110
const FRAMES = 12
const FRAME_MS = 100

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

  on('session.start', async ($, e, next) => {
    void checkTerminal($)
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    void checkTerminal($)
    return next(e)
  })

  on('ui.render', { component: 'Spinner' }, async ($, e, next) => {
    const line = await next(e)

    if (e.surface !== 'terminal' || !hasFont) {
      return line
    }

    drawnAt = await $.clock.now()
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

    return (
      <Box flexDirection="column">
        {line}
        {/* The line starts with a blank row; the icon is the first cell of the next. */}
        <Box position="absolute" top={1} left={0}>
          <Text color="claude">{String.fromCodePoint(FIRST + frame)}</Text>
        </Box>
      </Box>
    )
  })
}
