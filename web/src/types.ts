export interface HealthDetailVoicegw {
  profile?: string
  asr_engine?: { engine_id?: string }
  tts_engine?: { engine_id?: string }
  [key: string]: unknown
}

export interface HealthResponse {
  status: string
  database: string
  sops_loaded: number
  faqs_loaded: number
  voicegw: {
    reachable: boolean
    status_code: number | null
    detail?: HealthDetailVoicegw | string
  }
  llm: {
    reachable: boolean
    status_code: number | null
    model: string
    base_url: string
    detail?: string
  }
  livekit: {
    reachable: boolean
    status_code: number | null
    url: string
  }
}

export interface TokenResponse {
  token: string
  url: string
  room_name: string
  identity: string
  call_id: string
}

export interface AgentCallState {
  call_id?: string
  room_name?: string
  caller_identity?: string
  is_sip_call?: boolean
  detected_language?: string
  intent?: string
  summary?: string
  active_sop_id?: string | null
  active_sop_title?: string | null
  current_step_index?: number
  total_steps?: number
  completed_steps?: number[]
  handoff_triggered?: boolean
}

export interface TranscriptEntry {
  id: string
  role: 'user' | 'agent'
  text: string
  ts: string
}

export interface ToolCallLog {
  id: string
  tool: string
  latency_ms: number | string
  summary: string
  ts: string
}

export interface HandoffBannerState {
  eventType: 'handoff.simulated' | 'handoff.sip'
  handoffCode?: string
  targetExtension: string
  reason: string
  summary: string
  status?: string
}

export interface AudioInputDevice {
  deviceId: string
  label: string
}

export interface CallRecord {
  call_id: string
  room_name: string
  caller_identity: string
  is_sip_call: number
  detected_language: string
  intent: string
  active_sop_id: string | null
  current_step: number
  status: string
  summary: string
  started_at: string
  ended_at: string | null
  updated_at: string
}

export interface CallEventRecord {
  event_type: string
  payload: Record<string, unknown>
  created_at: string
}

export interface CallDetailRecord extends CallRecord {
  events: CallEventRecord[]
}

export interface SuggestionRecord {
  id: number
  suggestion_code: string
  call_id: string
  language: string
  category: string
  summary: string
  details: string
  priority: string
  webhook_status: string
  created_at: string
}

export interface TicketRecord {
  id: number
  ticket_code: string
  call_id: string
  sop_id: string
  sop_title: string
  status: string
  steps_completed: number
  total_steps: number
  notes: string
  created_at: string
}

export interface HandoffStepTried {
  step_number?: number
  instruction_en?: string
  instruction_ar?: string
  status?: string
}

export interface HandoffRecord {
  id: number
  handoff_code: string
  call_id: string
  mode: string
  target_extension: string
  reason: string
  summary: string
  steps_tried: HandoffStepTried[]
  status: string
  created_at: string
}

export interface SopStep {
  step_number: number
  instruction_ar: string
  instruction_en: string
  success_check: string
}

export interface SopDocument {
  id: string
  title_ar: string
  title_en: string
  triggers: string[]
  total_steps: number
  steps: SopStep[]
  escalation_note: string
}

export interface FaqItem {
  id: string
  keywords: string[]
  question_ar: string
  question_en: string
  answer_ar: string
  answer_en: string
}

