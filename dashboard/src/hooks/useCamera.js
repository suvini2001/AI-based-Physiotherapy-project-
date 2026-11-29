import { useCallback, useEffect, useRef, useState } from 'react'

export function cameraErrorMessage(error) {
  switch (error?.name) {
    case 'NotAllowedError':
    case 'SecurityError':
      return 'Camera permission was denied. Allow camera access for this site and in your operating system privacy settings, then try again.'
    case 'NotFoundError':
      return 'No camera was found. Connect or enable a webcam, then try again.'
    case 'NotReadableError':
    case 'TrackStartError':
      return 'The camera could not start. Close other camera apps (such as Teams or Zoom), check the camera privacy switch, and try again.'
    case 'OverconstrainedError':
      return 'The camera cannot provide a supported video stream. Try another webcam.'
    default:
      return error?.message || 'The camera could not start. Check browser and operating system camera permissions.'
  }
}

// Local preview only. This hook never sends frames or starts an AI session.
export function useCamera() {
  const video = useRef(null)
  const stream = useRef(null)
  const generation = useRef(0)
  const [status, setStatus] = useState('off')
  const [error, setError] = useState('')

  const release = useCallback(() => {
    generation.current += 1
    stream.current?.getTracks().forEach(track => track.stop())
    stream.current = null
    if (video.current) video.current.srcObject = null
  }, [video])

  const stop = useCallback(() => {
    release()
    setStatus('off')
  }, [release])

  const start = useCallback(async () => {
    if (stream.current?.active) return true
    const run = ++generation.current
    setStatus('opening'); setError('')
    let media
    try {
      if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
        throw new Error('Camera access requires localhost or HTTPS. Open this app at http://localhost:5180 on the computer running the demo; a plain HTTP network address cannot use the camera.')
      }
      // Ideal constraints allow cameras with other native resolutions.
      media = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 640 }, height: { ideal: 480 } }, audio: false })
      if (run !== generation.current || !video.current) {
        media.getTracks().forEach(track => track.stop())
        return false
      }
      stream.current = media
      video.current.srcObject = media
      await video.current.play()
      if (run !== generation.current) {
        media.getTracks().forEach(track => track.stop())
        return false
      }
      setStatus('ready')
      return true
    } catch (err) {
      media?.getTracks().forEach(track => track.stop())
      if (run !== generation.current) return false
      release()
      setStatus('off'); setError(cameraErrorMessage(err))
      return false
    }
  }, [release, video])

  useEffect(() => {
    window.addEventListener('pagehide', stop)
    return () => { window.removeEventListener('pagehide', stop); release() }
  }, [release, stop])

  return { start, stop, status, error, stream, video }
}
