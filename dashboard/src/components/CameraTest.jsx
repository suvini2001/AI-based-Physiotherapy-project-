import { Link } from 'react-router-dom'
import { useCamera } from '../hooks/useCamera'

export default function CameraTest() {
  const { video: videoRef, status, error, start, stop } = useCamera()
  return (
    <main className="min-h-screen bg-slate-950 text-white p-6 space-y-4">
      <h1 className="text-xl font-bold">Camera Test</h1>
      <p>This preview stays on your device. It does not require login, send frames, or run AI.</p>
      <video ref={videoRef} autoPlay playsInline muted className="w-full max-w-xl rounded-lg bg-black" />
      <p role="status">{status === 'opening' ? 'Waiting for camera permission. Allow access in the browser prompt, or press Stop Camera to cancel.' : status === 'ready' ? 'Camera preview is ready.' : 'Camera is off.'}</p>
      {error && <p role="alert" className="text-red-300">{error}</p>}
      <div className="flex gap-3">
        <button onClick={start} disabled={status !== 'off'} className="rounded bg-blue-600 px-4 py-2 disabled:opacity-50">Start Camera</button>
        <button onClick={stop} disabled={status === 'off'} className="rounded bg-red-600 px-4 py-2 disabled:opacity-50">Stop Camera</button>
      </div>
      <Link to="/patient" onClick={stop} className="block text-blue-300">Patient login</Link>
    </main>
  )
}
