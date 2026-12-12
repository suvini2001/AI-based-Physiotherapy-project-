/**
 * Contract tests, JavaScript side (Python side: backend/tests/test_contracts.py).
 * Both read the same files in contracts/. The frame fixture was written by
 * Python: decoding it here and encoding back to the same bytes is the
 * "one-frame round trip: encode in Python, decode in JavaScript".
 */
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import Ajv2020 from 'ajv/dist/2020.js'
import { decodeFrame, encodeFrame, fromHex, toHex, FRAME_SIZE } from '../../src/live/liveFrame.js'
import { LEVELS } from '../../src/live/quality.js'
import { encodeFrame as legacyEncode, MOCK_SESSIONS, poseFor } from '../../src/replayProducer.js'

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..')
const read = (p) => JSON.parse(readFileSync(join(root, p), 'utf8'))
const ajv = new Ajv2020({ strict: false, allErrors: true })

const compiled = new Map()
function validatorFor(schemaFile, def) {
  const key = `${schemaFile}/${def || ''}`
  if (!compiled.has(key)) {
    const schema = read(`contracts/${schemaFile}`)
    compiled.set(key, ajv.compile(def ? { ...schema, $id: `${schema.$id}/${def}`, oneOf: [{ $ref: `#/$defs/${def}` }] } : schema))
  }
  return compiled.get(key)
}

describe('live frame: Python -> JavaScript round trip', () => {
  const fixture = read('contracts/fixtures/live_frame_roundtrip.json')
  for (const c of fixture.cases) {
    it(`decodes and re-encodes ${c.hex}`, () => {
      const decoded = decodeFrame(fromHex(c.hex))
      expect(decoded).toEqual(c.decoded)
      expect(toHex(encodeFrame(c.input))).toBe(c.hex)
    })
  }

  it('rejects short frames and unknown versions', () => {
    expect(() => decodeFrame(new ArrayBuffer(5))).toThrow(/too short/)
    const bad = new Uint8Array(encodeFrame({ timestamp: 0, joint_angle: 1, state: 'READY', rep_count: 0 }))
    bad[0] = 9
    expect(() => decodeFrame(bad)).toThrow(/version/)
  })

  it('replayProducer frames are valid live frames', () => {
    const f = MOCK_SESSIONS[1].frames.at(-1)
    const buf = legacyEncode({ timestamp: 1, ...f, fault: f.fault_code })
    expect(buf.byteLength).toBe(FRAME_SIZE)
    expect(decodeFrame(buf).fault).toBe('body_sway')
    expect(poseFor(90).every(([i, x, y]) => i >= 0 && i < 33 && x >= 0 && x <= 1 && y >= 0 && y <= 1)).toBe(true)
  })
})

describe('JSON message schemas', () => {
  it('example live messages are valid', () => {
    const v = validatorFor('live_messages.v1.schema.json')
    for (const msg of read('contracts/examples/live_messages.json')) {
      expect(v(msg), JSON.stringify(v.errors)).toBe(true)
    }
  })

  it('the hello this client sends is valid', () => {
    const v = validatorFor('live_messages.v1.schema.json', 'hello')
    expect(v({ type: 'hello', contract_version: 1, role: 'subscriber', client: 'dashboard', last_seq: 3 })).toBe(true)
    expect(v({ type: 'hello', contract_version: 2, role: 'subscriber' })).toBe(false)
  })

  it('sync request and response examples are valid', () => {
    expect(validatorFor('sync.v1.schema.json', 'request')(read('contracts/examples/sync_request.json'))).toBe(true)
    expect(validatorFor('sync.v1.schema.json', 'response')(read('contracts/examples/sync_response.json'))).toBe(true)
    expect(validatorFor('sync.v1.schema.json', 'request')({ sessions: [{ exercise: 'x' }] })).toBe(false)
  })

  it('skeleton recording example is valid', () => {
    expect(validatorFor('skeleton_recording.v1.schema.json')(read('contracts/examples/skeleton_recording.json'))).toBe(true)
  })
})

describe('quality levels match network/quality.py', () => {
  it('same rates for every level', () => {
    const py = readFileSync(join(root, 'network/quality.py'), 'utf8')
    for (const [level, { frameHz, poseHz }] of Object.entries(LEVELS)) {
      expect(py).toContain(`${level}: {"frame_hz": ${frameHz}, "pose_hz": ${poseHz}}`)
    }
  })
})
