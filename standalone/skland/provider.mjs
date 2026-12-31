import { createClient } from 'skland-kit'
import { beijingDayKey } from '../../lib/tz.js'
import { execute } from '../daily.mjs'

export const GAMES = Object.freeze({
  1: 'arknights',
  3: 'endfield',
})

function authError() {
  return Object.assign(Error('authorization required'), { code: 'AUTH' })
}

export function isAuthError(error) {
  const status = Number(error?.response?.status ?? error?.cause?.status)
  const code = Number(error?.cause?.code)
  return [401, 403].includes(status) || [401, 10001].includes(code)
}

function timestamp(value) {
  const number = Number(value)
  if (!Number.isFinite(number) || number <= 0) throw Error('invalid server timestamp')
  return new Date(number * (number > 1e11 ? 1 : 1000))
}

export function attendanceSnapshot(role, data) {
  if (!data || !Array.isArray(data.calendar)) throw Error('invalid attendance response')
  if (role.gameId === 3) {
    if (typeof data.hasToday !== 'boolean' || !Array.isArray(data.first)) throw Error('invalid attendance response')
    return {
      active: data.hasToday || [...data.calendar, ...data.first].some(item => item?.available === true),
      checked: data.hasToday,
    }
  }
  if (!Array.isArray(data.records)) throw Error('invalid attendance response')
  const day = beijingDayKey(timestamp(data.currentTs))
  const checked = data.records.some(item => beijingDayKey(timestamp(item.ts)) === day)
  return { active: checked || data.calendar.some(item => item?.available === true), checked }
}

function attendanceOptions(role) {
  return role.gameId === 1
    ? { uid: role.uid, gameId: 1 }
    : { gameId: 3, roleId: role.roleId, serverId: role.serverId }
}

function awardCount(role, receipt) {
  if (role.gameId === 1) {
    if (!Array.isArray(receipt?.awards)) return 0
    return receipt.awards.reduce((sum, item) => sum + (Number.isSafeInteger(item?.count) ? item.count : 0), 0)
  }
  if (!Array.isArray(receipt?.awardIds)) return 0
  return receipt.awardIds.reduce((sum, item) => {
    const count = receipt.resourceInfoMap?.[item?.id]?.count
    return sum + (Number.isSafeInteger(count) ? count : 0)
  }, 0)
}

export function makeProvider(client, role) {
  let refreshed = false
  async function readStatus() {
    try {
      return attendanceSnapshot(role, await client.collections.game.getAttendanceStatus(attendanceOptions(role)))
    } catch (error) {
      if (!isAuthError(error) || refreshed) throw isAuthError(error) ? authError() : Error('status query failed')
      try {
        await client.refresh()
        refreshed = true
      } catch {
        throw authError()
      }
      try {
        return attendanceSnapshot(role, await client.collections.game.getAttendanceStatus(attendanceOptions(role)))
      } catch (retryError) {
        throw isAuthError(retryError) ? authError() : Error('status query failed')
      }
    }
  }
  return {
    id: `skland-${role.id}`,
    day: beijingDayKey,
    read: readStatus,
    async claim() {
      try {
        const receipt = await client.collections.game.attendance(attendanceOptions(role))
        return { state: 'signed', awards: awardCount(role, receipt) }
      } catch (error) {
        if (isAuthError(error)) throw authError()
        throw Error('claim failed')
      }
    },
    already() {
      return { outcome: 'already_claimed', awards: 0, awardsConfirmed: false }
    },
    verify(before, after, receipt) {
      if (after.checked && receipt?.state === 'already') return this.already(after)
      if (!after.checked) return { outcome: 'unconfirmed' }
      const awardsConfirmed = Number.isSafeInteger(receipt?.awards)
      return { outcome: 'claimed', awards: awardsConfirmed ? receipt.awards : 0, awardsConfirmed }
    },
  }
}

export function sklandClient(storage) {
  return createClient({ timeout: 30000, driver: storage.driver })
}

export async function executeRole(client, role, dir, action) {
  const result = await execute(makeProvider(client, role), dir, action)
  return { id: role.id, kind: GAMES[role.gameId], ...result }
}

export function rolesFromBindings(bindings) {
  if (!Array.isArray(bindings?.list)) throw Error('invalid binding response')
  const roles = []
  for (const group of bindings.list) {
    if (!Array.isArray(group?.bindingList)) continue
    for (const player of group.bindingList) {
      if (!player || player.isDelete || !GAMES[player.gameId]) continue
      if (player.gameId === 1 && typeof player.uid === 'string' && player.uid) {
        roles.push({
          gameId: 1, uid: player.uid, nickname: String(player.nickName || ''),
          channel: String(player.channelName || ''), enabled: true,
        })
      }
      if (player.gameId === 3 && Array.isArray(player.roles)) {
        for (const role of player.roles) {
          if (typeof role?.roleId !== 'string' || !role.roleId || typeof role.serverId !== 'string' || !role.serverId) continue
          roles.push({
            gameId: 3, roleId: role.roleId, serverId: role.serverId,
            nickname: String(role.nickname || ''), channel: String(role.serverName || ''), enabled: true,
          })
        }
      }
    }
  }
  return roles
}
