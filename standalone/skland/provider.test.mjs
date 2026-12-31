import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { execute } from '../daily.mjs'
import { attendanceSnapshot, makeProvider, rolesFromBindings, sklandClient } from './provider.mjs'
import { authStorage } from './storage.mjs'

const role = { id: '000000000001', gameId: 3, roleId: 'role', serverId: 'server' }
const pending = { currentTs: '1798752000', calendar: [{ available: true }], first: [], hasToday: false }
const signed = { ...pending, hasToday: true, calendar: [{ available: false }] }

async function fixture(t, reads, claim) {
  const dir = await mkdtemp(join(tmpdir(), 'skland-'))
  t.after(() => rm(dir, { recursive: true, force: true }))
  const calls = { reads: 0, claims: 0, refreshes: 0 }
  const client = {
    collections: { game: {
      async getAttendanceStatus() {
        const value = reads[Math.min(calls.reads++, reads.length - 1)]
        if (value instanceof Error) throw value
        return value
      },
      async attendance() {
        calls.claims++
        if (claim) return claim()
        return { awardIds: [{ id: 'a' }], resourceInfoMap: { a: { count: 2 } } }
      },
    } },
    async refresh() { calls.refreshes++ },
  }
  const provider = makeProvider(client, role)
  provider.day = () => '2027-01-01'
  return { calls, run: (action = 'run') => execute(provider, dir, action, async () => {}), dir }
}

test('Arknights and Endfield normalize their real response shapes', () => {
  const current = 1798752000
  assert.deepEqual(attendanceSnapshot({ gameId: 1 }, {
    currentTs: String(current), calendar: [{ available: true }],
    records: [{ ts: String(current - 86400) }],
  }), { active: true, checked: false })
  assert.equal(attendanceSnapshot({ gameId: 1 }, {
    currentTs: String(current), calendar: [], records: [{ ts: String(current) }],
  }).checked, true)
  assert.deepEqual(attendanceSnapshot(role, pending), { active: true, checked: false })
  assert.throws(() => attendanceSnapshot(role, { calendar: [] }))
})

test('already signed and status never submit', async t => {
  const { calls, run } = await fixture(t, [signed])
  assert.equal((await run('status')).checked, true)
  assert.equal((await run()).outcome, 'already_claimed')
  assert.equal(calls.claims, 0)
})

test('lost claim response is verified without a second submission', async t => {
  const { calls, run, dir } = await fixture(t, [pending, signed], async () => { throw Error('private') })
  const result = await run()
  assert.equal(result.outcome, 'claimed')
  assert.equal(result.awardsConfirmed, false)
  assert.equal(calls.claims, 1)
  assert.doesNotMatch(await readFile(join(dir, 'skland-000000000001.attempt.json'), 'utf8'), /private|role|server/)
})

test('unconfirmed checkpoint survives restart and later confirms', async t => {
  const { calls, run } = await fixture(t, [pending, pending, pending, pending, signed], async () => { throw Error('lost') })
  assert.equal((await run()).outcome, 'unconfirmed')
  assert.equal((await run()).outcome, 'claimed')
  assert.equal(calls.claims, 1)
})

test('authorization is refreshed once and a real denial stays needs_login', async t => {
  const denied = Object.assign(Error('private'), { cause: { code: 10001 } })
  const { calls, run } = await fixture(t, [denied, signed])
  assert.equal((await run('status')).checked, true)
  assert.equal(calls.refreshes, 1)
  const failure = await fixture(t, [denied])
  assert.deepEqual(await failure.run(), { outcome: 'needs_login' })
  assert.equal(failure.calls.claims, 0)
})

test('receipts count award entries instead of adding unlike resource units', async () => {
  const arknights = makeProvider({ collections: { game: { async attendance() {
    return { awards: [{ count: 3000 }, { count: 3 }] }
  } } } }, { gameId: 1, uid: 'ark' })
  assert.equal((await arknights.claim()).awards, 2)
  const endfield = makeProvider({ collections: { game: { async attendance() {
    return { awardIds: [{ id: 'a' }], resourceInfoMap: { a: { count: 2000 } } }
  } } } }, role)
  assert.equal((await endfield.claim()).awards, 1)
})

test('bindings include both games and omit deleted or unsupported players', () => {
  const roles = rolesFromBindings({ list: [{ bindingList: [
    { gameId: 1, uid: 'ark', nickName: '博士', channelName: '官服' },
    { gameId: 3, roles: [{ roleId: 'end', serverId: '1', nickname: '管理员', serverName: '国服' }] },
    { gameId: 1, uid: 'deleted', isDelete: true },
    { gameId: 2, uid: 'other' },
  ] }] })
  assert.equal(roles.length, 2)
  assert.deepEqual(roles.map(role => role.gameId), [1, 3])
  assert.equal(roles[1].roleId, 'end')
})

test('SDK storage persists only credential fields through the auth adapter', async () => {
  const storage = authStorage({ uid: 'user', cred: 'old', token: 'old', did: 'device' })
  const client = sklandClient(storage)
  await client.storage.setItem('skland:token', 'new')
  assert.deepEqual(storage.dump(), { uid: 'user', cred: 'old', token: 'new', did: 'device' })
})
