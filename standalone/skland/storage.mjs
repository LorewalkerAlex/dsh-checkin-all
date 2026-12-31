import { readFile, rename, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { STORAGE_CREDENTIAL_KEY, STORAGE_DID_KEY, STORAGE_OAUTH_TOKEN_KEY, STORAGE_USER_ID_KEY } from 'skland-kit'

const FIELDS = new Map([
  [STORAGE_OAUTH_TOKEN_KEY, 'token'],
  [STORAGE_CREDENTIAL_KEY, 'cred'],
  [STORAGE_USER_ID_KEY, 'uid'],
  [STORAGE_DID_KEY, 'did'],
])

export function authStorage(initial = {}) {
  const values = new Map()
  for (const [key, field] of FIELDS) {
    if (typeof initial[field] === 'string' && initial[field]) values.set(key, initial[field])
  }
  const driver = {
    async hasItem(key) { return values.has(key) },
    async getItem(key) { return values.get(key) ?? null },
    async setItem(key, value) { values.set(key, String(value)) },
    async removeItem(key) { values.delete(key) },
  }
  return {
    driver,
    dump() {
      const auth = {}
      for (const [key, field] of FIELDS) {
        if (values.has(key)) auth[field] = values.get(key)
      }
      return auth
    },
  }
}

export async function readAuth(dir) {
  const auth = JSON.parse(await readFile(join(dir, 'auth.json'), 'utf8'))
  if (!auth || typeof auth.uid !== 'string' || !auth.uid || typeof auth.cred !== 'string' || !auth.cred) {
    throw Object.assign(Error('invalid auth'), { code: 'AUTH' })
  }
  return auth
}

export async function saveAuth(dir, auth, previousUid) {
  if (!auth.uid || auth.uid !== previousUid || !auth.cred || !auth.token || !auth.did) {
    throw Error('refusing to replace account identity')
  }
  const file = join(dir, 'auth.json')
  const tmp = `${file}.${process.pid}.tmp`
  await writeFile(tmp, JSON.stringify(auth) + '\n', { mode: 0o600 })
  await rename(tmp, file)
}
