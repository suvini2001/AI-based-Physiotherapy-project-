import { useEffect, useRef } from 'react'

// MediaPipe Pose connections for the visible body (shoulders down).
const BONES = [
  [11, 12], [11, 13], [13, 15], [12, 14], [14, 16],
  [11, 23], [12, 24], [23, 24], [23, 25], [24, 26], [25, 27], [26, 28],
  [15, 17], [15, 19], [15, 21], [16, 18], [16, 20], [16, 22],
]

/**
 * Draws a stick figure from landmarks [[index, x, y], ...] (x, y from 0 to 1).
 * The three landmarks in `jointIds` (the measured angle) are highlighted.
 */
export default function SkeletonCanvas({ landmarks, jointIds, width = 360, height = 270, label }) {
  const ref = useRef(null)

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    const dpr = globalThis.devicePixelRatio || 1
    canvas.width = width * dpr
    canvas.height = height * dpr
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.fillStyle = '#0E1B2C'
    ctx.fillRect(0, 0, width, height)
    if (!landmarks?.length) {
      ctx.fillStyle = '#8A93A0'
      ctx.font = '13px Inter, sans-serif'
      ctx.textAlign = 'center'
      ctx.fillText(label || 'No skeleton yet', width / 2, height / 2)
      return
    }
    const at = Object.fromEntries(landmarks.map(([i, x, y]) => [i, [x * width, y * height]]))
    const measured = new Set(jointIds || [])
    ctx.lineCap = 'round'
    for (const [a, b] of BONES) {
      if (!at[a] || !at[b]) continue
      const hot = measured.has(a) && measured.has(b)
      ctx.strokeStyle = hot ? '#38bdf8' : '#CBD5E1'
      ctx.lineWidth = hot ? 6 : 4
      ctx.beginPath()
      ctx.moveTo(...at[a])
      ctx.lineTo(...at[b])
      ctx.stroke()
    }
    for (const [i, [x, y]] of Object.entries(at)) {
      ctx.fillStyle = measured.has(Number(i)) ? '#38bdf8' : '#F8FAFC'
      ctx.beginPath()
      ctx.arc(x, y, measured.has(Number(i)) ? 6 : 4, 0, Math.PI * 2)
      ctx.fill()
    }
  }, [landmarks, jointIds, width, height, label])

  return <canvas ref={ref} style={{ width, height }} className="rounded-xl" role="img"
    aria-label={landmarks?.length ? 'Live skeleton of the patient' : (label || 'No skeleton yet')} />
}
