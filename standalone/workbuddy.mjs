import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { homedir } from 'node:os'
import { BUDDY_PRODUCTS, buddyCheckin, fetchBuddyStatus } from '../lib/providers/buddy.js'
import { beijingDayKey } from '../lib/tz.js'
import { execute } from './daily.mjs'

export function workbuddy(auth) {
  const product = BUDDY_PRODUCTS.cn
  const credential = { access_token: auth.token, user_id: auth.uid, enterprise_id: auth.enterprise }
  return {
    id: 'workbuddy',
    day: beijingDayKey,
    async read() {
      if (!credential.access_token || !credential.user_id) throw Object.assign(Error(), { code: 'AUTH' })
      try {
        const s = await fetchBuddyStatus(product, credential, { strict: true })
        return { active: s.active, checked: s.todayCheckedIn, total: s.totalCredits,
          daily: s.dailyCredit, today: s.todayCredit, streak: s.streakDays }
      } catch (e) {
        if (e.code === 'BUDDY_AUTH') throw Object.assign(Error(), { code: 'AUTH' })
        throw e
      }
    },
    async claim() {
      const { state, credit } = await buddyCheckin(product, credential)
      return { state, credit }
    },
    already(s) {
      return { outcome: s.today > 0 && s.today >= s.daily ? 'already_claimed' : 'credit_mismatch',
        points: 0, total: s.total, streak: s.streak }
    },
    verify(before, after, receipt) {
      if (after.checked && receipt?.state === 'already') return this.already(after)
      if (!after.checked && receipt?.state === 'inactive') return { outcome: 'inactive' }
      const delta = after.total - before.total
      const verified = after.today > 0 && after.today >= before.daily && delta === after.today
        && (!receipt?.credit || receipt.credit === delta)
      const outcome = !after.checked ? 'unconfirmed' : verified ? 'claimed' : 'credit_mismatch'
      return { outcome, before: before.total, total: after.total,
        points: outcome === 'claimed' ? delta : 0, streak: after.streak }
    },
  }
}

if (import.meta.main) {
  process.umask(0o077)
  const dir = process.env.CHECKIN_HOME || join(homedir(), '.local', 'state', 'checkin', 'workbuddy')
  let result
  try {
    const auth = JSON.parse(await readFile(join(dir, 'auth.json'), 'utf8'))
    result = await execute(workbuddy(auth), dir, process.argv[2])
  } catch (error) {
    result = { outcome: error.code === 'ENOENT' ? 'needs_login' : 'execution_failed' }
  }
  process.stdout.write(JSON.stringify(result) + '\n')
  if (!['claimed', 'already_claimed', 'status'].includes(result.outcome)) process.exitCode = 1
}
