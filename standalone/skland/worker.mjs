import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import qrcode from 'qrcode-terminal'
import { pollScan, validateScan } from './scan.mjs'
import { authStorage, readAuth, saveAuth } from './storage.mjs'
import { executeRole, GAMES, rolesFromBindings, sklandClient } from './provider.mjs'

function roleIdentity(role) {
  return role.gameId === 1 ? `1:${role.uid}` : `3:${role.roleId}:${role.serverId}`
}

export function withRoleIds(roles) {
  const ids = new Set()
  return roles.map(role => {
    const id = createHash('sha256').update(roleIdentity(role)).digest('hex').slice(0, 12)
    if (ids.has(id)) throw Error('duplicate role')
    ids.add(id)
    return { id, kind: GAMES[role.gameId], ...role }
  })
}

async function bindings(client) {
  return withRoleIds(rolesFromBindings(await client.collections.player.getBinding()))
}

async function login() {
  const storage = authStorage()
  const client = sklandClient(storage)
  const scan = await client.collections.hypergryph.generateScanLoginUrl()
  validateScan(scan)
  process.stderr.write('请使用森空岛 App 扫描下方二维码并确认登录，二维码和备用深链请勿转发：\n')
  qrcode.generate(scan.scanUrl, { small: true }, code => process.stderr.write(code + '\n'))
  process.stderr.write(`${scan.scanUrl}\n`)
  const scanCode = await pollScan(client, scan.scanId)
  const oauth = await client.collections.hypergryph.getOAuthTokenByScanCode(scanCode)
  const grant = await client.collections.hypergryph.grantAuthorizeCode(oauth)
  await client.signIn(grant.code)
  const auth = storage.dump()
  if (!auth.uid || !auth.cred || !auth.token || !auth.did) throw Error('incomplete authorization')
  const roles = await bindings(client)
  if (!roles.length) throw Error('no supported roles')
  return { auth, roles }
}

async function loadRoles(dir) {
  const doc = JSON.parse(await readFile(join(dir, 'roles.json'), 'utf8'))
  if (!Array.isArray(doc?.roles) || !doc.roles.length) throw Error('no roles')
  return doc.roles.map(role => {
    if (!/^[0-9a-f]{12}$/.test(role.id) || !GAMES[role.gameId] || typeof role.enabled !== 'boolean') throw Error('invalid role')
    if (role.gameId === 1 && (typeof role.uid !== 'string' || !role.uid)) throw Error('invalid role')
    if (role.gameId === 3 && (typeof role.roleId !== 'string' || !role.roleId || typeof role.serverId !== 'string' || !role.serverId)) throw Error('invalid role')
    return role
  })
}

async function main() {
  const action = process.argv[2]
  if (action === 'login') return login()
  const dir = process.env.CHECKIN_HOME
  if (!dir || !['run', 'status', 'bindings'].includes(action)) throw Error('invalid command')
  const auth = await readAuth(dir)
  const storage = authStorage(auth)
  const client = sklandClient(storage)
  if (action === 'bindings') return { roles: await bindings(client) }
  const roles = await loadRoles(dir)
  const results = []
  for (const role of roles) {
    if (!role.enabled) {
      results.push({ id: role.id, kind: GAMES[role.gameId], outcome: 'disabled' })
      continue
    }
    try {
      results.push(await executeRole(client, role, dir, action))
    } catch {
      results.push({ id: role.id, kind: GAMES[role.gameId], outcome: 'execution_failed' })
    }
  }
  await saveAuth(dir, storage.dump(), auth.uid)
  return { roles: results }
}

try {
  const result = await main()
  process.stdout.write(JSON.stringify(result) + '\n')
  if (result.roles?.some(role => !['claimed', 'already_claimed', 'status', 'disabled'].includes(role.outcome))) process.exitCode = 1
} catch (error) {
  if (process.argv[2] === 'login') process.stderr.write('扫码登录未完成，请检查网络后重试。\n')
  process.stdout.write(JSON.stringify({ outcome: error?.code === 'AUTH' ? 'needs_login' : 'execution_failed' }) + '\n')
  process.exitCode = 1
}
