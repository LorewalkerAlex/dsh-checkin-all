import { setTimeout as sleep } from 'node:timers/promises'

export async function pollScan(client, scanId, wait = sleep, timeout = 300000) {
  const deadline = Date.now() + timeout
  while (Date.now() < deadline) {
    try {
      const status = await client.collections.hypergryph.getScanStatus(scanId)
      if (status.scanCode) return status.scanCode
      throw Error('scan status failed')
    } catch (error) {
      const status = Number(error?.cause?.status)
      if ([100, 101].includes(status)) {
        await wait(2500)
        continue
      }
      if ([102, 103].includes(status)) throw Error('scan expired')
      throw Error('scan status failed')
    }
  }
  throw Error('scan timeout')
}
