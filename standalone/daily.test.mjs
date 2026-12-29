import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { execute } from './daily.mjs'
import { workbuddy } from './workbuddy.mjs'

const ready = { active: true, checked: false, total: 300, daily: 100, today: 0, streak: 3 }
const paid = { ...ready, checked: true, total: 400, today: 100, streak: 4 }
async function fixture(t, ...reads) {
  const dir = await mkdtemp(join(tmpdir(), 'daily-'))
  t.after(() => rm(dir, { recursive: true, force: true }))
  const provider = workbuddy({ uid: 'test', token: 'private' })
  const read = async () => {
    const value = reads.shift() ?? Error('no response')
    if (value instanceof Error) throw value
    return value
  }
  if (reads.length) provider.read = read
  provider.day = () => '2026-01-02'
  const claim = t.mock.fn(async () => ({ state: 'signed', credit: 100 }))
  provider.claim = claim
  const run = (action = 'run') => execute(provider, dir, action, async () => {})
  return { provider, claim, run, dir }
}

test('status, invalid command and already signed never claim', async t => {
  const { claim, run } = await fixture(t, ready, paid)
  assert.equal((await run('status')).checked, false)
  await assert.rejects(run('cron'))
  assert.equal((await run()).points, 0)
  assert.equal(claim.mock.callCount(), 0)
})

test('concurrent callers, transient errors and delayed credit', async t => {
  const { claim, run } = await fixture(t, Error(), ready, ready, paid, paid)
  const results = await Promise.all([run(), run()])
  assert.deepEqual(results.map(r => r.points).sort(), [0, 100])
  assert.equal(claim.mock.callCount(), 1)
})

test('unconfirmed submission survives restart, late credit only checked', async t => {
  const { provider, run, dir } = await fixture(t, ready, ready, ready, ready, ready, paid)
  provider.claim = t.mock.fn(async () => { throw Error('private') })
  assert.equal((await run()).outcome, 'unconfirmed')
  assert.equal((await run()).outcome, 'unconfirmed')
  assert.equal((await run()).outcome, 'claimed')
  assert.equal(provider.claim.mock.callCount(), 1)
  assert.doesNotMatch(await readFile(join(dir, 'workbuddy.attempt.json'), 'utf8'), /private/)
})

test('checked flag cannot mask a mismatched or missing payout', async t => {
  const { run } = await fixture(t, ready, { ...paid, total: 300 }, { ...paid, today: 0 }, { ...paid, total: 500 })
  assert.equal((await run()).outcome, 'credit_mismatch')
})

test('server says already claimed during race', async t => {
  const { provider, run } = await fixture(t, ready, paid)
  provider.claim = async () => ({ state: 'already' })
  assert.equal((await run()).outcome, 'already_claimed')
})

test('no write on inactive activity or date rollover', async t => {
  const { provider, claim, run } = await fixture(t, { ...ready, active: false }, ready)
  assert.equal((await run()).outcome, 'inactive')
  let n = 0
  provider.day = () => ++n <= 2 ? 'today' : 'tomorrow'
  assert.equal((await run()).outcome, 'day_changed')
  assert.equal(claim.mock.callCount(), 0)
})

test('reject missing fields, auth denial, HTML and ambiguous status', async t => {
  const { run, claim } = await fixture(t)
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({ code: 0, data: { active: true } }))
  assert.equal((await run()).outcome, 'query_failed')
  fetch.mock.mockImplementation(async () => new Response('private', { status: 401 }))
  assert.deepEqual(await run(), { outcome: 'needs_login' })
  fetch.mock.mockImplementation(async () => new Response('private'))
  assert.deepEqual(await run(), { outcome: 'query_failed' })
  assert.equal(claim.mock.callCount(), 0)
})
