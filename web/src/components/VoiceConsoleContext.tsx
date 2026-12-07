import React from 'react'
import { createLocalAudioTrack, LocalAudioTrack, Room, RoomEvent, Track } from 'livekit-client'
import { useToast } from '@vertowave-products/ui'
import { createCallToken, fetchHealth, fetchSops } from '../api'
import type {
  AgentCallState,
  AudioInputDevice,
  HandoffBannerState,
  HealthResponse,
  SopDocument,
  ToolCallLog,
  TranscriptEntry,
} from '../types'

export type CallConnectionStatus = 'idle' | 'connecting' | 'connected'

const MIC_STORAGE_KEY = 'voice-agent:selected-mic-id'
const MIC_SIGNAL_THRESHOLD = 0.0005
const MIC_SILENCE_TIMEOUT_MS = 3500

function readStoredMicId(): string | null {
  try {
    return window.localStorage.getItem(MIC_STORAGE_KEY) || null
  } catch {
    return null
  }
}

function writeStoredMicId(deviceId: string | null): void {
  try {
    if (deviceId) {
      window.localStorage.setItem(MIC_STORAGE_KEY, deviceId)
    } else {
      window.localStorage.removeItem(MIC_STORAGE_KEY)
    }
  } catch {
    // Ignore storage errors in private contexts
  }
}

interface VoiceConsoleContextValue {
  health: HealthResponse | null
  healthLoading: boolean
  healthRefreshing: boolean
  healthError: string | null
  refreshHealth: () => Promise<void>
  sops: SopDocument[]
  callStatus: CallConnectionStatus
  roomName: string | null
  callId: string | null
  callerName: string
  setCallerName: (name: string) => void
  isMuted: boolean
  localMediaTrack: MediaStreamTrack | null
  audioDevices: AudioInputDevice[]
  selectedMicId: string | null
  activeMicLabel: string | null
  micSilentWarning: boolean
  selectMicrophone: (deviceId: string | null) => Promise<void>
  refreshAudioDevices: () => Promise<void>
  agentState: AgentCallState
  transcript: TranscriptEntry[]
  toolLogs: ToolCallLog[]
  handoffAlert: HandoffBannerState | null
  dataVersion: number
  startCall: (name?: string) => Promise<void>
  toggleMute: () => Promise<void>
  endCall: () => Promise<void>
  clearTranscript: () => void
  dismissHandoff: () => void
}

const VoiceConsoleContext = React.createContext<VoiceConsoleContextValue | null>(null)

function formatTimeNow(): string {
  return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export function VoiceConsoleProvider({ children }: { children: React.ReactNode }) {
  const toast = useToast()

  const [health, setHealth] = React.useState<HealthResponse | null>(null)
  const [healthLoading, setHealthLoading] = React.useState(true)
  const [healthRefreshing, setHealthRefreshing] = React.useState(false)
  const [healthError, setHealthError] = React.useState<string | null>(null)
  const [sops, setSops] = React.useState<SopDocument[]>([])

  const [callStatus, setCallStatus] = React.useState<CallConnectionStatus>('idle')
  const [roomName, setRoomName] = React.useState<string | null>(null)
  const [callId, setCallId] = React.useState<string | null>(null)
  const [callerName, setCallerName] = React.useState('web-tester')
  const [isMuted, setIsMuted] = React.useState(false)
  const [localMediaTrack, setLocalMediaTrack] = React.useState<MediaStreamTrack | null>(null)
  const [audioDevices, setAudioDevices] = React.useState<AudioInputDevice[]>([])
  const [selectedMicId, setSelectedMicId] = React.useState<string | null>(readStoredMicId)
  const [activeMicLabel, setActiveMicLabel] = React.useState<string | null>(null)
  const [micSilentWarning, setMicSilentWarning] = React.useState(false)

  const [agentState, setAgentState] = React.useState<AgentCallState>({})
  const [transcript, setTranscript] = React.useState<TranscriptEntry[]>([])
  const [toolLogs, setToolLogs] = React.useState<ToolCallLog[]>([])
  const [handoffAlert, setHandoffAlert] = React.useState<HandoffBannerState | null>(null)
  const [dataVersion, setDataVersion] = React.useState(0)

  const roomRef = React.useRef<Room | null>(null)
  const localTrackRef = React.useRef<LocalAudioTrack | null>(null)
  const activeCallIdRef = React.useRef<string | null>(null)
  const callAttemptRef = React.useRef<number>(0)
  const seenEventsRef = React.useRef<Set<string>>(new Set())
  const remoteAudioRef = React.useRef<HTMLDivElement | null>(null)
  const hasDetectedSignalRef = React.useRef<boolean>(false)

  const refreshAudioDevices = React.useCallback(async () => {
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.enumerateDevices) return
    try {
      const devices = await navigator.mediaDevices.enumerateDevices()
      const inputs = devices
        .filter((d) => d.kind === 'audioinput' && Boolean(d.deviceId))
        .map((d, idx) => ({
          deviceId: d.deviceId,
          label: d.label || `Microphone ${idx + 1}`,
        }))
      setAudioDevices(inputs)
    } catch {
      // Ignore device enumeration errors on restricted contexts
    }
  }, [])

  const refreshHealth = React.useCallback(async () => {
    setHealthRefreshing((prev) => (health !== null ? true : prev))
    try {
      const data = await fetchHealth()
      setHealth(data)
      setHealthError(null)
    } catch (err) {
      setHealthError(err instanceof Error ? err.message : 'Backend unreachable')
    } finally {
      setHealthLoading(false)
      setHealthRefreshing(false)
    }
  }, [health])

  React.useEffect(() => {
    void refreshHealth()
    void fetchSops().then(setSops).catch(() => undefined)
    void refreshAudioDevices()
    const timer = window.setInterval(() => {
      void refreshHealth()
    }, 15000)

    const mediaDevices = typeof navigator !== 'undefined' ? navigator.mediaDevices : undefined
    const handleDeviceChange = () => {
      void refreshAudioDevices()
    }
    mediaDevices?.addEventListener?.('devicechange', handleDeviceChange)

    return () => {
      window.clearInterval(timer)
      mediaDevices?.removeEventListener?.('devicechange', handleDeviceChange)
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const handleAgentEvent = React.useCallback(
    (ev: Record<string, unknown>) => {
      const eventType = typeof ev.event_type === 'string' ? ev.event_type : ''
      if (!eventType) return

      const evCallId = typeof ev.call_id === 'string' ? ev.call_id : ''
      if (activeCallIdRef.current && evCallId && evCallId !== activeCallIdRef.current) {
        return
      }

      const rawPayload = (ev.payload && typeof ev.payload === 'object' ? ev.payload : {}) as Record<
        string,
        unknown
      >
      const { state: payloadState, ...payload } = rawPayload
      const ts =
        typeof payload.ts === 'string' && payload.ts
          ? payload.ts
          : typeof ev.ts === 'string' && ev.ts
            ? ev.ts
            : formatTimeNow()
      const dedupKey = `${evCallId}:${eventType}:${JSON.stringify(payload)}`
      if (seenEventsRef.current.has(dedupKey)) return
      seenEventsRef.current.add(dedupKey)

      const nextState = (ev.state ?? payloadState) as AgentCallState | undefined
      if (nextState && typeof nextState === 'object') {
        setAgentState(nextState)
      }

      if (eventType === 'transcript.entry') {
        const text = typeof payload.text === 'string' ? payload.text : ''
        if (!text) return
        const role = payload.role === 'user' ? 'user' : 'agent'
        setTranscript((prev) => [
          ...prev,
          {
            id: `${Date.now()}-${prev.length}`,
            role,
            text,
            ts: typeof payload.ts === 'string' && payload.ts ? payload.ts : ts,
          },
        ])
      } else if (eventType === 'tool.call') {
        const tool = typeof payload.tool === 'string' ? payload.tool : 'unknown'
        const latencyMs =
          typeof payload.latency_ms === 'number' || typeof payload.latency_ms === 'string'
            ? payload.latency_ms
            : '—'
        const summary = typeof payload.summary === 'string' ? payload.summary : ''
        setToolLogs((prev) => [
          {
            id: `${Date.now()}-${prev.length}`,
            tool,
            latency_ms: latencyMs,
            summary,
            ts: typeof payload.ts === 'string' && payload.ts ? payload.ts : ts,
          },
          ...prev,
        ])
        setDataVersion((v) => v + 1)
      } else if (eventType === 'handoff.simulated' || eventType === 'handoff.sip') {
        setHandoffAlert({
          eventType,
          handoffCode: typeof payload.handoff_code === 'string' ? payload.handoff_code : undefined,
          targetExtension:
            typeof payload.target_extension === 'string' ? payload.target_extension : 'default',
          reason: typeof payload.reason === 'string' ? payload.reason : '',
          summary: typeof payload.summary === 'string' ? payload.summary : '',
          status: typeof payload.status === 'string' ? payload.status : undefined,
        })
        setDataVersion((v) => v + 1)
        toast({
          type: 'warning',
          title: eventType === 'handoff.sip' ? 'SIP transfer initiated' : 'Simulated handoff logged',
          message: typeof payload.reason === 'string' ? payload.reason : 'Escalated to human queue',
        })
      } else if (eventType === 'state.updated') {
        setDataVersion((v) => v + 1)
      }
    },
    [toast],
  )

  React.useEffect(() => {
    let ws: WebSocket | null = null
    let reconnectTimer: number | null = null
    let closed = false

    const connect = () => {
      if (closed) return
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      ws = new WebSocket(`${proto}//${window.location.host}/ws/events`)
      ws.onmessage = (msg) => {
        try {
          handleAgentEvent(JSON.parse(msg.data) as Record<string, unknown>)
        } catch {
          // ignore malformed WS frame
        }
      }
      ws.onclose = () => {
        if (!closed) {
          reconnectTimer = window.setTimeout(connect, 2000)
        }
      }
    }

    connect()
    return () => {
      closed = true
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer)
      if (ws) ws.close()
    }
  }, [handleAgentEvent])

  const cleanupCall = React.useCallback(() => {
    callAttemptRef.current += 1
    if (localTrackRef.current) {
      localTrackRef.current.stop()
      localTrackRef.current = null
    }
    roomRef.current = null
    if (remoteAudioRef.current) {
      remoteAudioRef.current.innerHTML = ''
    }
    hasDetectedSignalRef.current = false
    setLocalMediaTrack(null)
    setActiveMicLabel(null)
    setMicSilentWarning(false)
    setIsMuted(false)
    setCallStatus('idle')
  }, [])

  React.useEffect(() => {
    if (callStatus !== 'connected' || !localMediaTrack || isMuted) {
      setMicSilentWarning(false)
      if (callStatus !== 'connected' || !localMediaTrack) {
        hasDetectedSignalRef.current = false
      }
      return
    }

    if (localMediaTrack.muted || localMediaTrack.readyState === 'ended') {
      setMicSilentWarning(true)
    }

    const onTrackMute = () => setMicSilentWarning(true)
    const onTrackUnmute = () => {
      hasDetectedSignalRef.current = false
      setMicSilentWarning(false)
    }
    localMediaTrack.addEventListener?.('mute', onTrackMute)
    localMediaTrack.addEventListener?.('unmute', onTrackUnmute)

    let audioCtx: AudioContext | null = null
    let pollTimer: number | null = null
    const startedAt = Date.now()

    try {
      audioCtx = new AudioContext()
      if (audioCtx.state === 'suspended') {
        void audioCtx.resume().catch(() => undefined)
      }
      const stream = new MediaStream([localMediaTrack])
      const source = audioCtx.createMediaStreamSource(stream)
      const analyser = audioCtx.createAnalyser()
      analyser.fftSize = 512
      source.connect(analyser)
      const samples = new Float32Array(analyser.fftSize)

      pollTimer = window.setInterval(() => {
        if (localMediaTrack.muted || localMediaTrack.readyState === 'ended') {
          setMicSilentWarning(true)
          return
        }
        if (audioCtx && audioCtx.state === 'suspended') {
          void audioCtx.resume().catch(() => undefined)
          return
        }
        analyser.getFloatTimeDomainData(samples)
        let peak = 0
        for (let i = 0; i < samples.length; i++) {
          const v = Math.abs(samples[i])
          if (v > peak) peak = v
        }
        if (peak >= MIC_SIGNAL_THRESHOLD) {
          hasDetectedSignalRef.current = true
          setMicSilentWarning(false)
        } else if (!hasDetectedSignalRef.current && Date.now() - startedAt >= MIC_SILENCE_TIMEOUT_MS) {
          setMicSilentWarning(true)
        }
      }, 250)
    } catch {
      // Ignore AudioContext monitor setup failures
    }

    return () => {
      localMediaTrack.removeEventListener?.('mute', onTrackMute)
      localMediaTrack.removeEventListener?.('unmute', onTrackUnmute)
      if (pollTimer !== null) window.clearInterval(pollTimer)
      if (audioCtx) {
        audioCtx.close().catch(() => undefined)
      }
    }
  }, [callStatus, localMediaTrack, isMuted])

  const startCall = React.useCallback(
    async (requestedName?: string) => {
      if (callStatus !== 'idle') return
      const name = (requestedName ?? callerName).trim() || 'web-tester'
      setCallerName(name)
      setCallStatus('connecting')
      setHandoffAlert(null)
      setTranscript([])
      setToolLogs([])
      setAgentState({})
      seenEventsRef.current.clear()

      const attempt = callAttemptRef.current + 1
      callAttemptRef.current = attempt

      try {
        const tok = await createCallToken(name)
        if (callAttemptRef.current !== attempt) return
        activeCallIdRef.current = tok.call_id
        setCallId(tok.call_id)
        setRoomName(tok.room_name)

        const room = new Room({ adaptiveStream: true, dynacast: true })
        roomRef.current = room

        room.on(RoomEvent.TrackSubscribed, (track) => {
          if (track.kind === Track.Kind.Audio && remoteAudioRef.current) {
            const audioEl = track.attach()
            audioEl.autoplay = true
            remoteAudioRef.current.appendChild(audioEl)
          }
        })

        room.on(RoomEvent.TrackUnsubscribed, (track) => {
          track.detach().forEach((el) => el.remove())
        })

        room.on(RoomEvent.DataReceived, (payload, _participant, _kind, topic) => {
          if (topic && topic !== 'support.state') return
          try {
            const parsed = JSON.parse(new TextDecoder().decode(payload)) as Record<string, unknown>
            handleAgentEvent(parsed)
          } catch {
            // ignore non-json payload
          }
        })

        room.on(RoomEvent.Disconnected, () => {
          cleanupCall()
          setDataVersion((v) => v + 1)
        })

        await room.connect(tok.url, tok.token)
        if (callAttemptRef.current !== attempt) {
          await room.disconnect()
          return
        }

        // Enter connected state right away so Live badge and End call work even while mic permission is pending
        setIsMuted(false)
        setCallStatus('connected')
        setDataVersion((v) => v + 1)

        void (async () => {
          try {
            const baseOptions = {
              echoCancellation: true,
              noiseSuppression: true,
              autoGainControl: true,
            }
            let track: LocalAudioTrack
            try {
              track = await createLocalAudioTrack(
                selectedMicId ? { ...baseOptions, deviceId: { exact: selectedMicId } } : baseOptions,
              )
            } catch (deviceErr) {
              const errName = deviceErr instanceof Error ? deviceErr.name : ''
              if (selectedMicId && (errName === 'OverconstrainedError' || errName === 'NotFoundError')) {
                writeStoredMicId(null)
                setSelectedMicId(null)
                track = await createLocalAudioTrack(baseOptions)
                toast({
                  type: 'warning',
                  title: 'Saved microphone unavailable',
                  message: 'Fell back to browser default microphone.',
                })
              } else {
                throw deviceErr
              }
            }
            if (callAttemptRef.current !== attempt || roomRef.current !== room) {
              track.stop()
              return
            }
            localTrackRef.current = track
            hasDetectedSignalRef.current = false
            setMicSilentWarning(false)
            await room.localParticipant.publishTrack(track)
            setLocalMediaTrack(track.mediaStreamTrack)
            setActiveMicLabel(track.mediaStreamTrack.label || 'Default microphone')
            void refreshAudioDevices()
          } catch (micErr) {
            if (callAttemptRef.current !== attempt) return
            const msg = micErr instanceof Error ? micErr.message : 'Microphone access unavailable'
            toast({
              type: 'warning',
              title: 'Microphone unavailable',
              message: `Connected in listen-only mode (${msg}).`,
            })
          }
        })()
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Could not connect to LiveKit'
        toast({ type: 'error', title: 'Call connection failed', message })
        activeCallIdRef.current = null
        setCallId(null)
        setRoomName(null)
        cleanupCall()
      }
    },
    [callStatus, callerName, cleanupCall, handleAgentEvent, refreshAudioDevices, selectedMicId, toast],
  )

  const selectMicrophone = React.useCallback(
    async (deviceId: string | null) => {
      const normalized = deviceId || null
      setSelectedMicId(normalized)
      writeStoredMicId(normalized)
      hasDetectedSignalRef.current = false
      setMicSilentWarning(false)

      const track = localTrackRef.current
      if (!track) return
      try {
        await track.restartTrack({
          deviceId: normalized ? { exact: normalized } : undefined,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        })
        setLocalMediaTrack(track.mediaStreamTrack)
        setActiveMicLabel(track.mediaStreamTrack.label || 'Default microphone')
        void refreshAudioDevices()
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Unable to switch microphone'
        toast({ type: 'warning', title: 'Microphone switch failed', message: msg })
      }
    },
    [refreshAudioDevices, toast],
  )

  const toggleMute = React.useCallback(async () => {
    const track = localTrackRef.current
    if (!track) return
    if (isMuted) {
      hasDetectedSignalRef.current = false
      setMicSilentWarning(false)
      await track.unmute()
      setIsMuted(false)
    } else {
      await track.mute()
      setIsMuted(true)
    }
  }, [isMuted])

  const endCall = React.useCallback(async () => {
    if (roomRef.current) {
      await roomRef.current.disconnect()
    }
    cleanupCall()
    setDataVersion((v) => v + 1)
  }, [cleanupCall])

  const clearTranscript = React.useCallback(() => {
    setTranscript([])
  }, [])

  const dismissHandoff = React.useCallback(() => {
    setHandoffAlert(null)
  }, [])

  const value = React.useMemo<VoiceConsoleContextValue>(
    () => ({
      health,
      healthLoading,
      healthRefreshing,
      healthError,
      refreshHealth,
      sops,
      callStatus,
      roomName,
      callId,
      callerName,
      setCallerName,
      isMuted,
      localMediaTrack,
      audioDevices,
      selectedMicId,
      activeMicLabel,
      micSilentWarning,
      selectMicrophone,
      refreshAudioDevices,
      agentState,
      transcript,
      toolLogs,
      handoffAlert,
      dataVersion,
      startCall,
      toggleMute,
      endCall,
      clearTranscript,
      dismissHandoff,
    }),
    [
      health,
      healthLoading,
      healthRefreshing,
      healthError,
      refreshHealth,
      sops,
      callStatus,
      roomName,
      callId,
      callerName,
      isMuted,
      localMediaTrack,
      audioDevices,
      selectedMicId,
      activeMicLabel,
      micSilentWarning,
      selectMicrophone,
      refreshAudioDevices,
      agentState,
      transcript,
      toolLogs,
      handoffAlert,
      dataVersion,
      startCall,
      toggleMute,
      endCall,
      clearTranscript,
      dismissHandoff,
    ],
  )

  return (
    <VoiceConsoleContext.Provider value={value}>
      {children}
      <div ref={remoteAudioRef} className="voice-remote-audio" aria-hidden="true" />
    </VoiceConsoleContext.Provider>
  )
}

export function useVoiceConsole(): VoiceConsoleContextValue {
  const ctx = React.useContext(VoiceConsoleContext)
  if (!ctx) {
    throw new Error('useVoiceConsole must be used inside VoiceConsoleProvider')
  }
  return ctx
}

