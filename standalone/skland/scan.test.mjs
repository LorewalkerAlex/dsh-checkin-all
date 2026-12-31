import test from 'node:test'
import assert from 'node:assert/strict'
import { pollScan, validateScan } from './scan.mjs'

function client(states) {
  return { collections: { hypergryph: { async getScanStatus() {
    const state = states.shift()
    if (state === 0) return { scanCode: 'confirmed' }
    throw Object.assign(Error('waiting'), { cause: { status: state } })
  } } } }
}

test('SDK waiting errors 100 and 101 are polled until confirmation', async () => {
  const waits = []
  const code = await pollScan(client([100, 101, 0]), 'scan', async ms => waits.push(ms))
  assert.equal(code, 'confirmed')
  assert.deepEqual(waits, [2500, 2500])
})

test('expired, cancelled and malformed statuses do not exchange a token', async () => {
  for (const state of [102, 103, 500]) {
    await assert.rejects(pollScan(client([state]), 'scan', async () => {}))
  }
})

test('official Hypergryph deep link is bound to the returned scan ID', () => {
  assert.doesNotThrow(() => validateScan({ scanId: 'abc', scanUrl: 'hypergryph://scan_login?scanId=abc' }))
  for (const scanUrl of ['https://example.invalid/?scanId=abc', 'hypergryph://scan_login?scanId=other',
    'hypergryph://other?scanId=abc']) {
    assert.throws(() => validateScan({ scanId: 'abc', scanUrl }))
  }
})
