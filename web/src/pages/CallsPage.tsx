import React from 'react'
import { Link as RouterLink } from 'react-router-dom'
import {
  Badge,
  Button,
  ChatMessage,
  ChatThread,
  Chip,
  ContextMenuItem,
  CopyValue,
  DataTable,
  type DataTableColumn,
  DetailList,
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
  EmptyState,
  IconButton,
  Link,
  LogViewer,
  Page,
  PageContent,
  PageHeader,
  SearchInput,
  SectionHeader,
  SidePanel,
  Stack,
  Text,
  formatDateTime,
  useDocumentTitle,
} from '@vertowave-products/ui'
import { IconFilter, IconMore, IconRefresh, IconView } from '@vertowave-products/icons'
import {
  fetchCallDetail,
  fetchCalls,
  formatIntentLabel,
  intentBadgeStatus,
  languageLabel,
  normalizeLanguageCode,
  statusBadgeTone,
} from '../api'
import { useVoiceConsole } from '../components/VoiceConsoleContext'
import type { CallDetailRecord, CallRecord } from '../types'

const INTENTS = ['troubleshooting', 'suggestion', 'general_inquiry', 'human_handoff', 'pending'] as const
const LANGUAGES = ['ar', 'en', 'ar-en', 'unknown'] as const
const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`

export function CallsPage() {
  useDocumentTitle('Call history · Bilingual Support Agent')

  const { dataVersion } = useVoiceConsole()
  const [callsData, setCallsData] = React.useState<CallRecord[] | null>(null)
  const [refreshing, setRefreshing] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [query, setQuery] = React.useState('')
  const [intentFilter, setIntentFilter] = React.useState<string[]>([])
  const [langFilter, setLangFilter] = React.useState<string[]>([])

  const [selectedCallId, setSelectedCallId] = React.useState<string | null>(null)
  const [detail, setDetail] = React.useState<CallDetailRecord | null>(null)
  const [detailLoading, setDetailLoading] = React.useState(false)

  const calls = callsData ?? []
  const loading = callsData === null && !error

  const loadCalls = React.useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true)
    try {
      const items = await fetchCalls()
      setCallsData(items)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load calls')
    } finally {
      setRefreshing(false)
    }
  }, [])

  React.useEffect(() => {
    void loadCalls(false)
  }, [loadCalls, dataVersion])

  React.useEffect(() => {
    if (!selectedCallId) {
      setDetail(null)
      return
    }
    let cancelled = false
    setDetailLoading(true)
    void fetchCallDetail(selectedCallId)
      .then((res) => {
        if (!cancelled) setDetail(res)
      })
      .catch(() => {
        if (!cancelled) setDetail(null)
      })
      .finally(() => {
        if (!cancelled) setDetailLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [selectedCallId, dataVersion])

  const toggleIntent = (value: string, checked: boolean) => {
    setIntentFilter((prev) => (checked ? [...prev, value] : prev.filter((x) => x !== value)))
  }

  const toggleLanguage = (value: string, checked: boolean) => {
    setLangFilter((prev) => (checked ? [...prev, value] : prev.filter((x) => x !== value)))
  }

  const filtered = React.useMemo(() => {
    const q = query.trim().toLowerCase()
    return calls.filter((c) => {
      if (intentFilter.length > 0 && !intentFilter.includes(c.intent)) return false
      if (langFilter.length > 0 && !langFilter.includes(normalizeLanguageCode(c.detected_language))) return false
      if (!q) return true
      return [c.call_id, c.room_name, c.caller_identity, c.intent, c.active_sop_id ?? '', c.summary]
        .join(' ')
        .toLowerCase()
        .includes(q)
    })
  }, [calls, intentFilter, langFilter, query])

  const hasFilters = intentFilter.length > 0 || langFilter.length > 0

  const columns = React.useMemo<DataTableColumn<CallRecord>[]>(
    () => [
      {
        id: 'call',
        header: 'Call',
        type: 'device',
        grow: true,
        minWidth: 200,
        accessor: (row) => row.call_id,
        cell: (row) => (
          <Stack gap={2}>
            <Text variant="label" tone="primary" mono>
              {row.call_id}
            </Text>
            <Text variant="caption" tone="tertiary" lines={1}>
              {row.caller_identity} · {row.room_name}
            </Text>
          </Stack>
        ),
        sortable: true,
      },
      {
        id: 'language',
        header: 'Language',
        type: 'status',
        width: 136,
        hideable: true,
        accessor: 'detected_language',
        cell: (row) => (
          <Badge status={row.detected_language === 'unknown' ? 'neutral' : 'info'}>
            {languageLabel(row.detected_language)}
          </Badge>
        ),
        sortable: true,
      },
      {
        id: 'intent',
        header: 'Intent',
        type: 'status',
        width: 136,
        accessor: 'intent',
        cell: (row) => (
          <Badge status={intentBadgeStatus(row.intent)}>{formatIntentLabel(row.intent)}</Badge>
        ),
        sortable: true,
      },
      {
        id: 'sop',
        header: 'SOP',
        type: 'text',
        width: 136,
        hideable: true,
        accessor: (row) => row.active_sop_id ?? '—',
        cell: (row) => (
          <Text variant="caption" mono={Boolean(row.active_sop_id)} tone="secondary" lines={1}>
            {row.active_sop_id || '—'}
          </Text>
        ),
      },
      {
        id: 'status',
        header: 'Status',
        type: 'status',
        width: 160,
        accessor: 'status',
        cell: (row) => (
          <Badge status={statusBadgeTone(row.status)}>{row.status.replace(/_/g, ' ')}</Badge>
        ),
        sortable: true,
      },
      {
        id: 'started',
        header: 'Started',
        type: 'text',
        width: 160,
        hideable: true,
        accessor: 'started_at',
        cell: (row) => (
          <Text variant="caption" tone="tertiary">
            {row.started_at ? formatDateTime(row.started_at) : '—'}
          </Text>
        ),
        sortable: true,
      },
      {
        id: 'actions',
        header: '',
        type: 'actions',
        cell: (row) => (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <IconButton
                variant="ghost"
                size="small"
                icon={<IconMore />}
                aria-label={`Actions for ${row.call_id}`}
              />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem icon={<IconView />} onSelect={() => setSelectedCallId(row.call_id)}>
                View details
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        ),
      },
    ],
    [],
  )

  const transcriptEvents = React.useMemo(
    () =>
      (detail?.events ?? []).filter(
        (ev) => ev.event_type === 'transcript.entry' && typeof ev.payload?.text === 'string',
      ),
    [detail],
  )

  const toolLines = React.useMemo(
    () =>
      (detail?.events ?? [])
        .filter((ev) => ev.event_type === 'tool.call')
        .map((ev) => ({
          time: ev.created_at,
          level: 'info' as const,
          text: `${String(ev.payload.tool ?? 'tool')} (${String(ev.payload.latency_ms ?? '—')} ms) — ${String(ev.payload.summary ?? '')}`,
        })),
    [detail],
  )

  const aside = (
    <SidePanel
      open={Boolean(selectedCallId)}
      onOpenChange={(open) => {
        if (!open) setSelectedCallId(null)
      }}
      mode="auto"
      width={480}
      title={selectedCallId ?? 'Call details'}
      meta={
        detail
          ? [
              <Badge key="status" status={statusBadgeTone(detail.status)}>
                {detail.status.replace(/_/g, ' ')}
              </Badge>,
              detail.is_sip_call ? 'SIP call' : 'WebRTC test',
              languageLabel(detail.detected_language),
            ]
          : undefined
      }
    >
      <Stack gap={20}>
        <DetailList
          layout="columns"
          loading={detailLoading}
          items={[
            {
              label: 'Room',
              skeleton: 'copy',
              value: detail ? <CopyValue value={detail.room_name} label="Room name" /> : undefined,
            },
            { label: 'Caller', value: detail?.caller_identity },
            { label: 'Intent', value: formatIntentLabel(detail?.intent) },
            { label: 'Active SOP', value: detail?.active_sop_id || '—' },
            { label: 'Current step', value: String(detail?.current_step ?? 0) },
            {
              label: 'Summary',
              value: detail?.summary ? (
                <Text dir="auto" tone="primary">
                  {detail.summary}
                </Text>
              ) : (
                '—'
              ),
            },
          ]}
        />

        <Stack gap={12}>
          <SectionHeader title="Recorded transcript" count={transcriptEvents.length} level={3} />
          {transcriptEvents.length === 0 ? (
            <Text variant="caption" tone="tertiary">
              No speech turns recorded for this session yet.
            </Text>
          ) : (
            <ChatThread aria-label="Recorded conversation transcript">
              {transcriptEvents.map((ev, idx) => (
                <ChatMessage
                  key={`${ev.created_at}-${idx}`}
                  author={ev.payload.role === 'user' ? 'Caller' : 'Support agent'}
                  time={formatDateTime(ev.created_at)}
                  from={ev.payload.role === 'user' ? 'you' : 'other'}
                >
                  {String(ev.payload.text)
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
          )}
        </Stack>

        {toolLines.length > 0 && (
          <Stack gap={12}>
            <SectionHeader title="Tool calls" count={toolLines.length} level={3} />
            <LogViewer lines={toolLines} lineNumbers={false} wrap maxHeight={200} copyable />
          </Stack>
        )}
      </Stack>
    </SidePanel>
  )

  return (
    <Page aside={aside}>
      <PageHeader
        title="Call history"
        description={
          callsData
            ? `${plural(callsData.length, 'recorded session')} · open any row for transcript & tool replay`
            : error
              ? 'Could not load recorded sessions'
              : 'Loading recorded call sessions…'
        }
        actions={
          <Button
            variant="secondary"
            icon={<IconRefresh />}
            loading={refreshing}
            onClick={() => void loadCalls(true)}
          >
            Refresh
          </Button>
        }
      />

      <PageContent>
        <DataTable
          aria-label="Call history"
          density="comfortable"
          columns={columns}
          data={filtered}
          getRowId={(r) => r.call_id}
          loading={loading}
          refreshing={refreshing}
          pagination
          activeRowId={selectedCallId}
          onRowClick={(row) => setSelectedCallId(row.call_id)}
          rowContextMenu={(row) => (
            <ContextMenuItem icon={<IconView />} onSelect={() => setSelectedCallId(row.call_id)}>
              View details
            </ContextMenuItem>
          )}
          toolbar={
            <Stack direction="horizontal" gap={8} align="center" wrap>
              <SearchInput
                id="calls-search"
                name="calls_search"
                aria-label="Search call history"
                placeholder="Search call ID, caller, intent, SOP…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onClear={() => setQuery('')}
                width={280}
              />
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="secondary" icon={<IconFilter />}>
                    Filters
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent>
                  <DropdownMenuLabel>Intent</DropdownMenuLabel>
                  {INTENTS.map((intent) => (
                    <DropdownMenuCheckboxItem
                      key={intent}
                      checked={intentFilter.includes(intent)}
                      onCheckedChange={(on) => toggleIntent(intent, Boolean(on))}
                      description={`${calls.filter((c) => c.intent === intent).length} calls`}
                    >
                      {formatIntentLabel(intent)}
                    </DropdownMenuCheckboxItem>
                  ))}
                  <DropdownMenuLabel>Language</DropdownMenuLabel>
                  {LANGUAGES.map((lang) => (
                    <DropdownMenuCheckboxItem
                      key={lang}
                      checked={langFilter.includes(lang)}
                      onCheckedChange={(on) => toggleLanguage(lang, Boolean(on))}
                      description={`${calls.filter((c) => normalizeLanguageCode(c.detected_language) === lang).length} calls`}
                    >
                      {languageLabel(lang)}
                    </DropdownMenuCheckboxItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>
            </Stack>
          }
          filters={
            hasFilters && (
              <>
                {intentFilter.map((val) => (
                  <Chip
                    key={`intent-${val}`}
                    field="Intent"
                    onRemove={() => toggleIntent(val, false)}
                  >
                    {formatIntentLabel(val)}
                  </Chip>
                ))}
                {langFilter.map((val) => (
                  <Chip key={`lang-${val}`} field="Language" onRemove={() => toggleLanguage(val, false)}>
                    {languageLabel(val)}
                  </Chip>
                ))}
                <Link
                  size="small"
                  href="#"
                  onClick={(e) => {
                    e.preventDefault()
                    setIntentFilter([])
                    setLangFilter([])
                  }}
                >
                  Clear filters
                </Link>
              </>
            )
          }
          empty={
            error ? (
              <EmptyState
                type="error"
                title="Could not load call history"
                description={error}
                primaryAction={
                  <Button size="small" onClick={() => void loadCalls(true)}>
                    Retry
                  </Button>
                }
              />
            ) : query.trim() || hasFilters ? (
              <EmptyState
                type="no-results"
                title={
                  query.trim() && hasFilters
                    ? `No filtered calls match “${query.trim()}”`
                    : hasFilters
                      ? 'No calls match these filters'
                      : `No calls match “${query.trim()}”`
                }
                description="Adjust your search or clear active filters."
                primaryAction={
                  <Button
                    variant="secondary"
                    size="small"
                    onClick={() => {
                      setQuery('')
                      setIntentFilter([])
                      setLangFilter([])
                    }}
                  >
                    {hasFilters && query.trim()
                      ? 'Clear search and filters'
                      : hasFilters
                        ? 'Clear filters'
                        : 'Clear search'}
                  </Button>
                }
              />
            ) : (
              <EmptyState
                type="first-use"
                title="No calls recorded yet"
                description="Place a test call from the Voice console to inspect live triage and transcripts."
                primaryAction={
                  <Button size="small" asChild>
                    <RouterLink to="/">Go to Voice console</RouterLink>
                  </Button>
                }
              />
            )
          }
        />
      </PageContent>
    </Page>
  )
}
