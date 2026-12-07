import React from 'react'
import { Link as RouterLink } from 'react-router-dom'
import {
  Alert,
  Badge,
  Button,
  Card,
  ChatMessage,
  ChatThread,
  DetailList,
  Grid,
  LogViewer,
  Page,
  PageContent,
  PageHeader,
  ProgressBar,
  Select,
  Stack,
  StatCard,
  Stepper,
  Text,
  TextField,
  useDocumentTitle,
} from '@vertowave-products/ui'
import { IconCpu, IconPhone, IconRadioTower, IconRefresh, IconServer } from '@vertowave-products/icons'
import { AudioVisualizer } from '../components/AudioVisualizer'
import { useVoiceConsole } from '../components/VoiceConsoleContext'
import { formatIntentLabel, intentBadgeStatus, languageLabel, statusBadgeTone } from '../api'
import type { HealthDetailVoicegw } from '../types'

export function VoiceConsole() {
  useDocumentTitle('Voice console · Bilingual Support Agent')

  const {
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
    agentState,
    transcript,
    toolLogs,
    handoffAlert,
    startCall,
    toggleMute,
    endCall,
    clearTranscript,
    dismissHandoff,
  } = useVoiceConsole()

  const isConnected = callStatus === 'connected'
  const isConnecting = callStatus === 'connecting'

  const voicegwDetail =
    health?.voicegw.detail && typeof health.voicegw.detail === 'object'
      ? (health.voicegw.detail as HealthDetailVoicegw)
      : undefined
  const profileName = voicegwDetail?.profile ? voicegwDetail.profile.toUpperCase() : healthError ? 'Offline' : 'Offline'
  const sttEngine = voicegwDetail?.asr_engine?.engine_id ?? 'uninitialized'
  const ttsEngine = voicegwDetail?.tts_engine?.engine_id ?? 'uninitialized'

  const sopMatch = React.useMemo(
    () => sops.find((item) => item.id === agentState.active_sop_id),
    [sops, agentState.active_sop_id],
  )

  const currentStep = Number(agentState.current_step_index ?? 0)
  const totalSteps = Number(agentState.total_steps ?? sopMatch?.total_steps ?? 0)
  const sopPct = totalSteps > 0 ? Math.min(100, Math.round((currentStep / totalSteps) * 100)) : 0

  const stepperSteps = React.useMemo(() => {
    if (!sopMatch) return []
    return sopMatch.steps.map((step) => ({
      label: `Step ${step.step_number}`,
      description: step.instruction_en,
    }))
  }, [sopMatch])

  const logLines = React.useMemo(
    () =>
      toolLogs.map((entry) => ({
        time: entry.ts,
        level: 'info' as const,
        text: `${entry.tool} (${entry.latency_ms} ms) — ${entry.summary}`,
      })),
    [toolLogs],
  )

  const micOptions = React.useMemo(
    () =>
      audioDevices.map((dev) => ({
        value: dev.deviceId,
        label: dev.label,
      })),
    [audioDevices],
  )
  const isStereoMix = Boolean(activeMicLabel && /stereo mix/i.test(activeMicLabel))

  const headerBadge =
    callStatus === 'connected' ? (
      <Badge status="success">Live call</Badge>
    ) : callStatus === 'connecting' ? (
      <Badge status="info">Connecting</Badge>
    ) : (
      <Badge status="neutral">Ready</Badge>
    )

  return (
    <Page>
      <PageHeader
        title="Voice console"
        badge={headerBadge}
        description="Arabic, English, and code-switched WebRTC caller with live SOP triage and inspection"
        actions={
          <>
            <Button variant="secondary" asChild>
              <RouterLink to="/calls">Call history</RouterLink>
            </Button>
            <Button
              variant="secondary"
              icon={<IconRefresh />}
              loading={healthRefreshing}
              onClick={() => void refreshHealth()}
            >
              Refresh status
            </Button>
          </>
        }
      />

      <PageContent gap={16}>
        {handoffAlert && (
          <Alert
            type="warning"
            fullWidth
            title={
              handoffAlert.eventType === 'handoff.sip'
                ? `SIP REFER transfer initiated (${handoffAlert.targetExtension})`
                : `Human handoff logged (${handoffAlert.targetExtension})`
            }
            onDismiss={dismissHandoff}
          >
            {handoffAlert.reason}
            {handoffAlert.summary ? ` — ${handoffAlert.summary}` : ''}
          </Alert>
        )}

        <Grid columns={3} minColumnWidth={220} gap={16}>
          <StatCard
            label="Voice gateway"
            icon={<IconRadioTower />}
            value={health?.voicegw.reachable ? profileName : 'Offline'}
            badge={
              <Badge status={health?.voicegw.reachable ? 'success' : 'error'}>
                {health?.voicegw.reachable ? 'Online' : 'Offline'}
              </Badge>
            }
            footer={health?.voicegw.reachable ? `${sttEngine} · ${ttsEngine}` : 'Port 8000 unreachable'}
            loading={healthLoading && !health}
            refreshing={healthRefreshing}
          />
          <StatCard
            label="Language model"
            icon={<IconCpu />}
            value={health?.llm.reachable ? 'Ready' : 'Offline'}
            badge={
              <Badge status={health?.llm.reachable ? 'success' : 'error'}>
                {health?.llm.reachable ? 'Online' : 'Offline'}
              </Badge>
            }
            footer={health?.llm.model ?? 'Configured endpoint'}
            loading={healthLoading && !health}
            refreshing={healthRefreshing}
          />
          <StatCard
            label="Knowledge & LiveKit"
            icon={<IconServer />}
            value={health ? health.sops_loaded : 0}
            unit="SOPs"
            badge={
              <Badge status={health?.livekit.reachable ? 'success' : 'error'}>
                {health?.livekit.reachable ? 'LiveKit online' : 'LiveKit offline'}
              </Badge>
            }
            footer={health ? `${health.faqs_loaded} FAQs loaded` : 'Connecting to backend'}
            loading={healthLoading && !health}
            refreshing={healthRefreshing}
          />
        </Grid>

        <Grid columns="1fr 1.35fr" gap={16} align="start">
          <Stack gap={16}>
            <Card
              title="Call session"
              description={
                roomName ? `Room ${roomName} · ${callId ?? ''}` : 'Connect your microphone to talk with the agent'
              }
            >
              <Stack gap={12}>
                <Stack direction="horizontal" gap={8} align="end" wrap>
                  <TextField
                    id="caller-identity"
                    name="caller_identity"
                    label="Caller identity"
                    size="medium"
                    value={callerName}
                    onChange={(e) => setCallerName(e.target.value)}
                    placeholder="web-tester"
                    disabled={isConnected || isConnecting}
                  />
                  {!isConnected ? (
                    <Button
                      variant="primary"
                      size="medium"
                      icon={<IconPhone />}
                      loading={isConnecting}
                      onClick={() => void startCall(callerName)}
                    >
                      Start test call
                    </Button>
                  ) : (
                    <>
                      {localMediaTrack && (
                        <Button variant="secondary" size="medium" onClick={() => void toggleMute()}>
                          {isMuted ? 'Unmute mic' : 'Mute mic'}
                        </Button>
                      )}
                      <Button variant="destructive" size="medium" onClick={() => void endCall()}>
                        End call
                      </Button>
                    </>
                  )}
                </Stack>

                <Select
                  id="microphone-input"
                  name="microphone_input"
                  label="Microphone input"
                  size="medium"
                  allowNone
                  noneLabel="Browser default microphone"
                  options={micOptions}
                  value={selectedMicId}
                  onValueChange={(value) => void selectMicrophone(value)}
                  disabled={isConnecting}
                  helper={
                    activeMicLabel
                      ? `Active microphone: ${activeMicLabel}`
                      : audioDevices.length > 0
                        ? 'Select which input device Edge publishes when you start the call.'
                        : 'Input devices appear with full names after microphone permission is granted.'
                  }
                />

                {isConnected && localMediaTrack && !isMuted && isStereoMix && (
                  <Alert type="warning" title="Stereo Mix selected instead of a microphone">
                    Active device &quot;{activeMicLabel}&quot; records system playback rather than your voice. Switch
                    Microphone input above to Microphone Array.
                  </Alert>
                )}

                {isConnected && localMediaTrack && !isMuted && !isStereoMix && micSilentWarning && (
                  <Alert type="warning" title="No microphone audio detected">
                    Active device &quot;{activeMicLabel ?? 'Default microphone'}&quot; is sending silence. Switch
                    Microphone input above, check Windows Sound input volume, or press your laptop mic mute key (Fn+F4).
                  </Alert>
                )}

                <AudioVisualizer track={localMediaTrack} isMuted={isMuted} active={isConnected} />
                <Text variant="caption" tone="tertiary">
                  {isConnected
                    ? !localMediaTrack
                      ? 'Connected to LiveKit — awaiting microphone access (or use End call to hang up).'
                      : isMuted
                        ? `Microphone muted (${activeMicLabel ?? 'Default'}) — press Unmute mic to speak again.`
                        : `Streaming microphone (${activeMicLabel ?? 'Default'}) via LiveKit WebRTC.`
                    : 'No active call room. Click Start test call to speak.'}
                </Text>
              </Stack>
            </Card>

            <Card
              title="Triage & SOP progress"
              description="Automatic intent classification, language detection, and single-step guidance"
              action={
                <Badge status={intentBadgeStatus(agentState.intent)}>
                  {formatIntentLabel(agentState.intent)}
                </Badge>
              }
            >
              <Stack gap={16}>
                <DetailList
                  layout="columns"
                  items={[
                    {
                      label: 'Language',
                      value: (
                        <Badge status={agentState.detected_language ? 'info' : 'neutral'}>
                          {languageLabel(agentState.detected_language)}
                        </Badge>
                      ),
                    },
                    {
                      label: 'Active SOP',
                      value: agentState.active_sop_title || agentState.active_sop_id || '—',
                    },
                    {
                      label: 'Call state',
                      value: (
                        <Badge status={statusBadgeTone(agentState.handoff_triggered ? 'escalated' : callStatus)}>
                          {agentState.handoff_triggered
                            ? 'Escalated'
                            : isConnected
                              ? 'Active'
                              : 'Idle'}
                        </Badge>
                      ),
                    },
                  ]}
                />

                <ProgressBar
                  value={sopPct}
                  label={totalSteps > 0 ? `Step ${currentStep} of ${totalSteps}` : 'Awaiting troubleshooting SOP'}
                />

                {stepperSteps.length > 0 && (
                  <Stepper
                    orientation="vertical"
                    current={Math.max(0, currentStep - 1)}
                    steps={stepperSteps}
                  />
                )}
              </Stack>
            </Card>
          </Stack>

          <Stack gap={16}>
            <Card
              title="Live transcript"
              description="Real-time caller and agent turns from voicegw STT & LLM"
              action={
                transcript.length > 0 ? (
                  <Button variant="ghost" size="small" onClick={clearTranscript}>
                    Clear
                  </Button>
                ) : undefined
              }
            >
              {transcript.length === 0 ? (
                <Text variant="base" tone="tertiary">
                  Transcript entries appear here as soon as voice turns are transcribed and answered.
                </Text>
              ) : (
                <div className="voice-chat-scroll">
                  <ChatThread aria-label="Live customer support conversation">
                    {transcript.map((item) => (
                      <ChatMessage
                        key={item.id}
                        author={item.role === 'user' ? callerName || 'Caller' : 'Support agent'}
                        time={item.ts}
                        from={item.role === 'user' ? 'you' : 'other'}
                      >
                        {item.text
                          .split(/\r?\n/)
                          .map((line) => line.trim())
                          .filter(Boolean)
                          .map((line, i) => (
                            <Text key={i} as="p" tone="primary" dir="auto">
                              {line}
                            </Text>
                          ))}
                      </ChatMessage>
                    ))}
                  </ChatThread>
                </div>
              )}
            </Card>

            <LogViewer
              title="Agent tool telemetry"
              lines={
                logLines.length > 0
                  ? logLines
                  : ['Waiting for agent tool calls during an active call session.']
              }
              lineNumbers={false}
              wrap
              maxHeight={240}
              copyable
            />
          </Stack>
        </Grid>
      </PageContent>
    </Page>
  )
}
