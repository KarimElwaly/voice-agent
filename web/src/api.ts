import type {
  CallDetailRecord,
  CallRecord,
  FaqItem,
  HandoffRecord,
  HealthResponse,
  SopDocument,
  SuggestionRecord,
  TicketRecord,
  TokenResponse,
} from './types'

async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  if (!response.ok) {
    const body = await response.text().catch(() => '')
    throw new Error(body || `Request failed (${response.status})`)
  }
  return response.json() as Promise<T>
}

export function fetchHealth(): Promise<HealthResponse> {
  return getJson<HealthResponse>('/api/health')
}

export function createCallToken(callerName: string): Promise<TokenResponse> {
  return getJson<TokenResponse>('/api/token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ caller_name: callerName.trim() || 'web-tester' }),
  })
}

export async function fetchCalls(): Promise<CallRecord[]> {
  const data = await getJson<{ items?: CallRecord[] }>('/api/calls')
  return data.items ?? []
}

export function fetchCallDetail(callId: string): Promise<CallDetailRecord> {
  return getJson<CallDetailRecord>(`/api/calls/${encodeURIComponent(callId)}`)
}

export async function fetchSuggestions(): Promise<SuggestionRecord[]> {
  const data = await getJson<{ items?: SuggestionRecord[] }>('/api/suggestions')
  return data.items ?? []
}

export async function fetchTickets(): Promise<TicketRecord[]> {
  const data = await getJson<{ items?: TicketRecord[] }>('/api/tickets')
  return data.items ?? []
}

export async function fetchHandoffs(): Promise<HandoffRecord[]> {
  const data = await getJson<{ items?: HandoffRecord[] }>('/api/handoffs')
  return data.items ?? []
}

export async function fetchSops(): Promise<SopDocument[]> {
  const data = await getJson<{ items?: SopDocument[] }>('/api/sops')
  return data.items ?? []
}

export async function fetchFaqs(): Promise<FaqItem[]> {
  const data = await getJson<{ items?: FaqItem[] }>('/api/faqs')
  return data.items ?? []
}

export function formatIntentLabel(intent?: string | null): string {
  switch (intent) {
    case 'troubleshooting':
      return 'Troubleshooting'
    case 'suggestion':
      return 'Suggestion'
    case 'general_inquiry':
      return 'General inquiry'
    case 'human_handoff':
      return 'Human handoff'
    case 'pending':
    case undefined:
    case null:
    case '':
      return 'Pending'
    default:
      return intent.replace(/_/g, ' ')
  }
}

export function intentBadgeStatus(intent?: string | null): 'info' | 'warning' | 'success' | 'error' | 'neutral' {
  switch (intent) {
    case 'troubleshooting':
      return 'warning'
    case 'suggestion':
      return 'info'
    case 'general_inquiry':
      return 'success'
    case 'human_handoff':
      return 'error'
    default:
      return 'neutral'
  }
}

export function normalizeLanguageCode(lang?: string | null): 'ar' | 'en' | 'ar-en' | 'unknown' {
  const val = (lang ?? '').trim().toLowerCase()
  if (!val || val === 'unknown') return 'unknown'
  if (val === 'mixed' || val === 'ar-en' || val.includes('mixed')) return 'ar-en'
  if (val.startsWith('ar')) return 'ar'
  if (val.startsWith('en')) return 'en'
  return 'ar-en'
}

export function languageLabel(lang?: string | null): string {
  switch (normalizeLanguageCode(lang)) {
    case 'ar':
      return 'Arabic'
    case 'en':
      return 'English'
    case 'ar-en':
      return 'Code-switched'
    default:
      return 'Auto-detect'
  }
}

export function statusBadgeTone(status?: string | null): 'success' | 'warning' | 'error' | 'info' | 'neutral' {
  const s = (status ?? '').toLowerCase()
  if (['resolved', 'completed', 'active', 'delivered', 'sent', 'online', 'ready', 'sip_refer_initiated'].includes(s)) {
    return 'success'
  }
  if (['escalated', 'simulated_logged', 'pending', 'in_progress', 'skipped', 'warning'].includes(s)) {
    return 'warning'
  }
  if (['failed', 'error', 'offline', 'unreachable'].includes(s)) {
    return 'error'
  }
  if (['token_issued', 'high', 'urgent'].includes(s)) {
    return 'info'
  }
  return 'neutral'
}

