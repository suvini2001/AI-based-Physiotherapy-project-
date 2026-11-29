import { test, expect } from '@playwright/test'
import { randomUUID } from 'node:crypto'
const api = 'http://127.0.0.1:18001'
async function account(request) {
  const response = await request.post(`${api}/patient/register-secure`, { data: { name: `Fictional AI ${randomUUID()}`, password: process.env.WEB_TEST_PASSWORD } })
  const user = await response.json()
  const login = await request.post(`${api}/auth/login`, { form: { username: 'DRTEST', password: process.env.WEB_TEST_PASSWORD } })
  const clinician = await login.json()
  await request.post(`${api}/api/prescriptions`, { headers: { Authorization: `Bearer ${clinician.access_token}` }, data: { patient_id: user.patient.id, exercise: 'shoulder_abduction', target_reps: 2 } })
  return user
}
async function enter(page, user) {
  await page.goto('/patient')
  await page.evaluate(token => sessionStorage.setItem('patient_token', token), user.access_token)
  await page.goto('/patient/exercise-real')
  await expect(page.getByRole('heading', { name: 'Camera exercise analysis' })).toBeVisible()
}

test('real worker processes synthetic camera and discards without saving', async ({ page, request }) => {
  test.skip(!process.env.AI_PYTHON, 'Requires isolated AI runtime')
  test.setTimeout(90000)
  const user = await account(request)
  await enter(page, user)
  await expect(page.getByRole('button', { name: 'Start real analysis' })).toBeDisabled()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Start real analysis' }).click()
  await expect(page.getByText('Tracking: unavailable', { exact: false })).toBeVisible({ timeout: 45000 })
  await expect(page.getByRole('button', { name: 'Finish and save results' })).toBeDisabled()
  await page.getByRole('button', { name: 'Stop and discard / Reset' }).click()
  await expect(page.getByRole('button', { name: 'Start real analysis' })).toBeEnabled()
  const history = await request.get(`${api}/patient/me/last-session`, { headers: { Authorization: `Bearer ${user.access_token}` } })
  expect((await history.json()).date).toBeNull()
})

test('completion and save UI contract fixture releases camera', async ({ page, request }) => {
  const user = await account(request)
  await enter(page, user)
  let saves = 0
  // UI fixture only, not evidence of motion inference or database persistence.
  await page.route('**/patient/me/ai-sessions', route => route.fulfill({ json: { session_id: 'ui-fixture', prescription: { exercise: 'shoulder_abduction', target_reps: 2 } } }))
  await page.route('**/patient/me/ai-sessions/ui-fixture/frame', route => route.fulfill({ json: { phase: 'COMPLETE', rep_count: 2, joint_angle: 30, tracking: true, state: 'RESTING', angle_source: 'raw', feedback: 'Target reached.' } }))
  await page.route('**/patient/me/ai-sessions/ui-fixture/finish', route => { saves++; return route.fulfill({ json: { saved: true, session_id: 1, total_reps: 2 } }) })
  await page.route('**/patient/me/ai-sessions/ui-fixture', route => route.fulfill({ json: { discarded: true } }))
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Start real analysis' }).click()
  await expect(page.getByText('COMPLETE', { exact: true })).toBeVisible()
  expect(await page.locator('video').evaluate(video => video.srcObject)).toBeNull()
  await page.getByRole('button', { name: 'Finish and save results' }).click()
  await expect(page.getByText('Saved 2 repetitions.', { exact: false })).toBeVisible()
  expect(saves).toBe(1)
})

test('late AI startup is discarded after navigation', async ({ page, request }) => {
  const user = await account(request)
  await enter(page, user)
  let releaseStart, discarded = false
  const wait = new Promise(resolve => { releaseStart = resolve })
  await page.route('**/patient/me/ai-sessions', async route => { await wait; await route.fulfill({ json: { session_id: 'late-fixture', prescription: { target_reps: 2 } } }) })
  await page.route('**/patient/me/ai-sessions/late-fixture', route => { discarded = true; return route.fulfill({ json: { discarded: true } }) })
  await page.getByRole('checkbox').check()
  const started = page.waitForRequest(r => r.url().endsWith('/patient/me/ai-sessions'))
  await page.getByRole('button', { name: 'Start real analysis' }).click()
  await started
  await page.getByRole('link', { name: 'Patient dashboard' }).click()
  releaseStart()
  await expect.poll(() => discarded).toBeTruthy()
})

test('camera preview works when AI is unavailable and startup failure keeps preview', async ({ page, request }) => {
  const user = await account(request)
  await page.route('**/patient/me/ai-status', route => route.fulfill({ json: { available: false, reason: 'Test runtime unavailable' } }))
  await enter(page, user)
  await page.getByRole('link', { name: 'Patient dashboard' }).click()
  await expect(page.getByText('Test runtime unavailable')).toBeVisible()
  await page.getByRole('button', { name: 'Open Real AI Session' }).click()
  let starts = 0, frames = 0
  await page.route('**/patient/me/ai-sessions', route => { starts++; return route.fulfill({ status: 503, json: { detail: 'Test AI startup failure' } }) })
  page.on('request', request => { if (request.url().endsWith('/frame')) frames++ })
  await page.getByRole('button', { name: 'Start camera preview' }).click()
  await expect(page.getByText('Camera preview is ready.')).toBeVisible()
  expect(starts).toBe(0)
  expect(frames).toBe(0)
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Start real analysis' }).click()
  await expect(page.getByRole('alert')).toHaveText('Test AI startup failure')
  expect(await page.locator('video').evaluate(video => video.srcObject?.active)).toBe(true)
  expect(starts).toBe(1)
  expect(frames).toBe(0)
  await page.getByRole('button', { name: 'Stop camera preview' }).click()
  expect(await page.locator('video').evaluate(video => video.srcObject)).toBeNull()
})

for (const [name, message] of [
  ['NotAllowedError', 'Camera permission was denied'],
  ['NotFoundError', 'No camera was found'],
  ['NotReadableError', 'Close other camera apps'],
]) {
  test(`real camera explains ${name} without starting AI`, async ({ page, request }) => {
    const user = await account(request)
    await page.addInitScript(name => {
      navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('test camera failure', name))
    }, name)
    await enter(page, user)
    let starts = 0
    page.on('request', request => { if (request.url().endsWith('/ai-sessions')) starts++ })
    await page.getByRole('checkbox').check()
    await page.getByRole('button', { name: 'Start real analysis' }).click()
    await expect(page.getByRole('alert')).toContainText(message)
    expect(starts).toBe(0)
    expect(await page.locator('video').evaluate(video => video.srcObject)).toBeNull()
  })
}

test('standalone camera cancels pending permissions and releases a late stream', async ({ page }) => {
  await page.addInitScript(() => {
    const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    navigator.mediaDevices.getUserMedia = () => new Promise(resolve => {
      window.releaseTestCamera = async () => {
        const stream = await original({ video: true })
        window.testCameraStream = stream
        resolve(stream)
      }
    })
  })
  await page.goto('/camera-test')
  await page.getByRole('button', { name: 'Start Camera', exact: true }).click()
  await expect(page.getByText('Waiting for camera permission.', { exact: false })).toBeVisible()
  await page.getByRole('button', { name: 'Stop Camera', exact: true }).click()
  await page.getByRole('link', { name: 'Patient login' }).click()
  await page.evaluate(() => window.releaseTestCamera())
  await expect.poll(() => page.evaluate(() => window.testCameraStream.getTracks().every(t => t.readyState === 'ended'))).toBe(true)
})

test('standalone camera explains an insecure browser context', async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(window, 'isSecureContext', { value: false }))
  await page.goto('/camera-test')
  await page.getByRole('button', { name: 'Start Camera', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('Camera access requires localhost or HTTPS')
})

test('live monitoring defaults to an existing patient rather than ID one', async ({ page, request }) => {
  const login = await request.post(`${api}/auth/login`, { form: { username: 'DRTEST', password: process.env.WEB_TEST_PASSWORD } })
  const clinician = await login.json()
  await page.goto('/login')
  await page.evaluate(account => {
    localStorage.setItem('physio_token', account.access_token)
    localStorage.setItem('physio_user', JSON.stringify(account.physio))
  }, clinician)
  await page.route('**/api/patients', route => route.fulfill({ json: [{ id: 47, name: 'Fictional live patient' }] }))
  await page.route('**/api/patients/*/ai-live', route => route.fulfill({ json: { active: false, measurement: null } }))
  await page.goto('/live')
  await expect(page.getByRole('combobox')).toHaveValue('47')
  const polling = page.waitForRequest(r => r.url().endsWith('/api/patients/47/ai-live'))
  await page.getByRole('button', { name: 'Connect', exact: true }).click()
  await polling
  await page.getByRole('button', { name: 'Disconnect', exact: true }).click()
})
