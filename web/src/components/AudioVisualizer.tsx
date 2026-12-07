import React from 'react'

interface AudioVisualizerProps {
  track: MediaStreamTrack | null
  isMuted: boolean
  active: boolean
}

export function AudioVisualizer({ track, isMuted, active }: AudioVisualizerProps) {
  const canvasRef = React.useRef<HTMLCanvasElement | null>(null)

  React.useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const styles = getComputedStyle(document.documentElement)
    const activeColor = styles.getPropertyValue('--vui-color-brand-default').trim() || 'currentColor'
    const mutedColor = styles.getPropertyValue('--vui-color-text-tertiary').trim() || 'currentColor'

    if (!track || !active) {
      ctx.clearRect(0, 0, canvas.width, canvas.height)
      ctx.fillStyle = mutedColor
      const bars = 24
      const barW = Math.max(4, canvas.width / bars - 3)
      for (let i = 0; i < bars; i++) {
        ctx.fillRect(i * (barW + 3), canvas.height - 6, barW, 3)
      }
      return
    }

    let frame = 0
    let audioCtx: AudioContext | null = null
    try {
      audioCtx = new AudioContext()
      if (audioCtx.state === 'suspended') {
        void audioCtx.resume().catch(() => undefined)
      }
      const stream = new MediaStream([track])
      const source = audioCtx.createMediaStreamSource(stream)
      const analyser = audioCtx.createAnalyser()
      analyser.fftSize = 64
      source.connect(analyser)

      const data = new Uint8Array(analyser.frequencyBinCount)
      const draw = () => {
        frame = requestAnimationFrame(draw)
        if (audioCtx && audioCtx.state === 'suspended') {
          void audioCtx.resume().catch(() => undefined)
        }
        analyser.getByteFrequencyData(data)
        ctx.clearRect(0, 0, canvas.width, canvas.height)
        const barW = Math.max(4, canvas.width / data.length - 2)
        ctx.fillStyle = isMuted ? mutedColor : activeColor
        for (let i = 0; i < data.length; i++) {
          const raw = data[i] / 255
          const ratio = isMuted ? 0.05 : Math.pow(raw, 0.75)
          const h = Math.max(3, ratio * (canvas.height - 8))
          ctx.fillRect(i * (barW + 2), canvas.height - h, barW, h)
        }
      }
      draw()
    } catch {
      // Fallback static baseline if AudioContext fails
    }

    return () => {
      if (frame) cancelAnimationFrame(frame)
      if (audioCtx) {
        audioCtx.close().catch(() => undefined)
      }
    }
  }, [track, isMuted, active])

  return (
    <div className="voice-visualizer-frame">
      <canvas
        ref={canvasRef}
        className="voice-visualizer-canvas"
        width={480}
        height={64}
        aria-label="Live microphone waveform"
      />
    </div>
  )
}

