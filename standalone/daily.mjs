// One account per private directory. A submission is recorded before sending it.
// Even a process crash must not turn an unknown result into a second claim.
import { readFile, rename, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { withFileLock } from '../lib/lock.js'

async function readAttempt(file, day) {
  try {
    const row = JSON.parse(await readFile(file, 'utf8'))
    if (typeof row.day !== 'string' || !row.before) throw Error('invalid checkpoint')
    return row.day === day ? row : null
  } catch (error) {
    if (error.code !== 'ENOENT') throw error
    return null
  }
}

async function save(file, data) {
  const tmp = file + '.' + process.pid + '.tmp'
  await writeFile(tmp, JSON.stringify(data) + '\n', { mode: 0o600 })
  await rename(tmp, file)
}

// Providers return only safe numeric/boolean snapshots. Never persist API replies.
export async function execute(provider, dir, action, wait = sleep) {
  if (!['status', 'run'].includes(action)) throw Error('expected status or run')
  const file = join(dir, provider.id + '.attempt.json')
  const day = provider.day()
  async function query(delays, verify) {
    let snapshot
    for (const delay of delays) {
      if (delay) await wait(delay)
      if (provider.day() !== day) return { outcome: 'day_changed' }
      try {
        snapshot = await provider.read()
      } catch (error) {
        if (error.code === 'AUTH') return { outcome: 'needs_login' }
        continue
      }
      if (provider.day() !== day) return { outcome: 'day_changed' }
      if (!verify || verify(snapshot)) break
    }
    return snapshot ? { snapshot } : { outcome: 'query_failed' }
  }
  if (action === 'status') {
    const result = await query([0])
    return result.snapshot ? { outcome: 'status', ...result.snapshot } : result
  }
  return withFileLock(file + '.lock', async () => {
    const previous = await readAttempt(file, day)
    const initial = await query([0, 2000, 6000])
    if (!initial.snapshot) return initial
    const now = initial.snapshot
    const before = previous?.before ?? now
    if (!previous && now.checked) return provider.already(now)
    if (!previous && !now.active) return { outcome: 'inactive' }
    if (!previous && provider.day() !== day) return { outcome: 'day_changed' }
    let receipt = previous?.receipt
    let after = now
    if (!previous) {
      await save(file, { day, before, outcome: 'submitted' })
      // A lost response and a successful response both need verification.
      try { receipt = await provider.claim() } catch { /* never re-submit */ }
      if (receipt) await save(file, { day, before, receipt, outcome: 'submitted' })
      const result = await query([1000, 2000, 6000], s => provider.verify(before, s, receipt).outcome === 'claimed')
      if (!result.snapshot) return { outcome: 'unconfirmed' }
      after = result.snapshot
    }
    const result = provider.verify(before, after, receipt)
    await save(file, { day, before, after, receipt, outcome: result.outcome })
    if (previous?.outcome === 'claimed' && result.outcome === 'claimed') return provider.already(after)
    return result
  }, { timeoutMs: 2000 })
}
