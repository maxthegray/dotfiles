import { expect, mock, test } from 'claude-code/testing'

type Mode = 'requesting' | 'responding' | 'thinking' | 'tool-input' | 'tool-use'

const spinner = (mode: Mode) =>
  ({
    plugin: 'logo-pulse',
    component: 'Spinner',
    surface: 'terminal',
    props: { word: 'Simmering', message: null, suffix: '…', mode },
  }) as const

const glowOf = async (ui: { findAll: Function }, color: string) =>
  (await ui.findAll({ type: 'Text' })).find((t: any) => t.props.color === color)?.text ?? ''

for (const mode of ['requesting', 'responding', 'thinking', 'tool-input', 'tool-use'] as const) {
  test(`the wave never rests while ${mode}`, async ($, on) => {
    const clock = mock.clock(on)
    const ui = await $.ui.mount(spinner(mode))
    const glows: string[] = []

    for (let i = 0; i < 13; i++) {
      glows.push(await glowOf(ui, 'claudeShimmer'))
      await clock.advance(200)
    }

    expect(glows).toEqual(['…', 'g…', 'ng…', 'ing', 'rin', 'eri', 'mer', 'mme', 'imm', 'Sim', 'Si', 'S', ''])
    await ui.unmount()
  })
}

test('a long think goes deeper violet', async ($, on) => {
  const clock = mock.clock(on)
  const ui = await $.ui.mount(spinner('thinking'))
  await clock.advance(14_800)
  expect(await glowOf(ui, 'claudeShimmer')).toBe('Sim')

  await clock.advance(400)
  expect(await glowOf(ui, 'claudeShimmer')).toBe('')
  expect(await glowOf(ui, 'warningShimmer')).toBe('S')
  await ui.unmount()
})

test('a reply that may have stalled is left to Claude Code', async ($, on) => {
  const clock = mock.clock(on)
  const ui = await $.ui.mount(spinner('responding'))
  await clock.advance(14_800)
  expect(await glowOf(ui, 'claudeShimmer')).toBe('Sim')

  await clock.advance(400)
  expect(await glowOf(ui, 'claudeShimmer')).toBe('')
  await ui.unmount()
})

test('a new turn starts the wait again', async ($, on) => {
  const clock = mock.clock(on)
  on('turn.start', (_, e) => ({ turnId: e.turnId }))
  on('process.run', () => ({ value: { stdout: 'xterm', stderr: '', code: 0 } }) as any)
  const ui = await $.ui.mount(spinner('responding'))
  await clock.advance(15_600)

  await $.turn.start({ turnId: 't2', prompt: 'hi' } as any)
  await clock.advance(400)
  expect(await glowOf(ui, 'claudeShimmer')).toBe('ng…')
  await ui.unmount()
})
