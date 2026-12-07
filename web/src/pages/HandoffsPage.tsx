import React from 'react'
import { Link as RouterLink, useSearchParams } from 'react-router-dom'
import {
  Badge,
  Button,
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
  Page,
  PageContent,
  PageHeader,
  SearchInput,
  SectionHeader,
  SidePanel,
  Stack,
  Stepper,
  Tab,
  TabList,
  TabPanel,
  Tabs,
  Text,
  formatDateTime,
  useDocumentTitle,
} from '@vertowave-products/ui'
import { IconFilter, IconMore, IconRefresh, IconView } from '@vertowave-products/icons'
import { fetchHandoffs, fetchTickets, statusBadgeTone } from '../api'
import { useVoiceConsole } from '../components/VoiceConsoleContext'
import type { HandoffRecord, TicketRecord } from '../types'

const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`

type InspectedRecord =
  | { kind: 'handoff'; row: HandoffRecord }
  | { kind: 'ticket'; row: TicketRecord }
  | null

export function HandoffsPage() {
  useDocumentTitle('Handoffs & tickets · Bilingual Support Agent')

  const [params, setParams] = useSearchParams()
  const activeTab = params.get('tab') === 'tickets' ? 'tickets' : 'handoffs'

  const { dataVersion } = useVoiceConsole()
  const [handoffsData, setHandoffsData] = React.useState<HandoffRecord[] | null>(null)
  const [ticketsData, setTicketsData] = React.useState<TicketRecord[] | null>(null)
  const [refreshing, setRefreshing] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [query, setQuery] = React.useState('')
  const [modeFilter, setModeFilter] = React.useState<string[]>([])
  const [ticketStatusFilter, setTicketStatusFilter] = React.useState<string[]>([])
  const [inspected, setInspected] = React.useState<InspectedRecord>(null)

  const handoffs = handoffsData ?? []
  const tickets = ticketsData ?? []
  const loading = (handoffsData === null || ticketsData === null) && !error

  const loadAll = React.useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true)
    try {
      const [hnd, tkt] = await Promise.all([fetchHandoffs(), fetchTickets()])
      setHandoffsData(hnd)
      setTicketsData(tkt)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load escalation queue')
    } finally {
      setRefreshing(false)
    }
  }, [])

  React.useEffect(() => {
    void loadAll(false)
  }, [loadAll, dataVersion])

  const filteredHandoffs = React.useMemo(() => {
    const q = query.trim().toLowerCase()
    return handoffs.filter((h) => {
      if (modeFilter.length > 0 && !modeFilter.includes(h.mode)) return false
      if (!q) return true
      return [h.handoff_code, h.call_id, h.mode, h.target_extension, h.reason, h.summary]
        .join(' ')
        .toLowerCase()
        .includes(q)
    })
  }, [handoffs, modeFilter, query])

  const ticketStatuses = React.useMemo(
    () => Array.from(new Set(tickets.map((t) => t.status).filter(Boolean))).sort(),
    [tickets],
  )

  const filteredTickets = React.useMemo(() => {
    const q = query.trim().toLowerCase()
    return tickets.filter((t) => {
      if (ticketStatusFilter.length > 0 && !ticketStatusFilter.includes(t.status)) return false
      if (!q) return true
      return [t.ticket_code, t.call_id, t.sop_id, t.sop_title, t.status, t.notes]
        .join(' ')
        .toLowerCase()
        .includes(q)
    })
  }, [tickets, ticketStatusFilter, query])

  const handoffColumns = React.useMemo<DataTableColumn<HandoffRecord>[]>(
    () => [
      {
        id: 'handoff',
        header: 'Escalation',
        type: 'device',
        grow: true,
        minWidth: 220,
        accessor: 'reason',
        cell: (row) => (
          <Stack gap={2}>
            <Text variant="label" tone="primary" dir="auto" lines={1}>
              {row.reason}
            </Text>
            <Text variant="caption" tone="tertiary" dir="auto" lines={1}>
              {row.handoff_code} · {row.summary}
            </Text>
          </Stack>
        ),
        sortable: true,
      },
      {
        id: 'mode',
        header: 'Mode',
        type: 'status',
        width: 112,
        accessor: 'mode',
        cell: (row) => (
          <Badge status={row.mode === 'sip_refer' ? 'info' : 'warning'}>
            {row.mode === 'sip_refer' ? 'SIP REFER' : 'Simulated'}
          </Badge>
        ),
      },
      {
        id: 'target',
        header: 'Target',
        type: 'text',
        width: 112,
        accessor: 'target_extension',
        cell: (row) => (
          <Text variant="caption" mono>
            {row.target_extension}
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
      },
      {
        id: 'created',
        header: 'Created',
        type: 'text',
        width: 160,
        hideable: true,
        accessor: 'created_at',
        cell: (row) => (
          <Text variant="caption" tone="tertiary">
            {formatDateTime(row.created_at)}
          </Text>
        ),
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
                aria-label={`Actions for ${row.handoff_code}`}
              />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem
                icon={<IconView />}
                onSelect={() => setInspected({ kind: 'handoff', row })}
              >
                View details
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        ),
      },
    ],
    [],
  )

  const ticketColumns = React.useMemo<DataTableColumn<TicketRecord>[]>(
    () => [
      {
        id: 'ticket',
        header: 'Ticket',
        type: 'device',
        grow: true,
        minWidth: 220,
        accessor: (row) => row.sop_title || row.sop_id,
        cell: (row) => (
          <Stack gap={2}>
            <Text variant="label" tone="primary" lines={1}>
              {row.sop_title || row.sop_id}
            </Text>
            <Text variant="caption" tone="tertiary" dir="auto" lines={1}>
              {row.ticket_code} · {row.notes || row.call_id}
            </Text>
          </Stack>
        ),
        sortable: true,
      },
      {
        id: 'progress',
        header: 'Steps',
        type: 'numeric',
        width: 104,
        accessor: 'steps_completed',
        cell: (row) => (
          <Text variant="caption" mono>
            {row.steps_completed}/{row.total_steps}
          </Text>
        ),
      },
      {
        id: 'status',
        header: 'Status',
        type: 'status',
        width: 136,
        accessor: 'status',
        cell: (row) => (
          <Badge status={statusBadgeTone(row.status)}>{row.status.replace(/_/g, ' ')}</Badge>
        ),
        sortable: true,
      },
      {
        id: 'created',
        header: 'Created',
        type: 'text',
        width: 160,
        hideable: true,
        accessor: 'created_at',
        cell: (row) => (
          <Text variant="caption" tone="tertiary">
            {formatDateTime(row.created_at)}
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
                aria-label={`Actions for ${row.ticket_code}`}
              />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem
                icon={<IconView />}
                onSelect={() => setInspected({ kind: 'ticket', row })}
              >
                View details
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        ),
      },
    ],
    [],
  )

  const sidePanel = (
    <SidePanel
      open={Boolean(inspected)}
      onOpenChange={(open) => {
        if (!open) setInspected(null)
      }}
      mode="auto"
      width={480}
      title={
        inspected?.kind === 'handoff'
          ? inspected.row.handoff_code
          : inspected?.kind === 'ticket'
            ? inspected.row.ticket_code
            : 'Details'
      }
      meta={
        inspected?.kind === 'handoff'
          ? [
              <Badge key="mode" status={inspected.row.mode === 'sip_refer' ? 'info' : 'warning'}>
                {inspected.row.mode === 'sip_refer' ? 'SIP REFER' : 'Simulated WebRTC'}
              </Badge>,
              <Badge key="st" status={statusBadgeTone(inspected.row.status)}>
                {inspected.row.status}
              </Badge>,
            ]
          : inspected?.kind === 'ticket'
            ? [
                <Badge key="st" status={statusBadgeTone(inspected.row.status)}>
                  {inspected.row.status}
                </Badge>,
                inspected.row.sop_id,
              ]
            : undefined
      }
    >
      {inspected?.kind === 'handoff' && (
        <Stack gap={20}>
          <DetailList
            layout="columns"
            items={[
              {
                label: 'Call ID',
                value: <CopyValue value={inspected.row.call_id} label="Call ID" />,
              },
              { label: 'Target ext', value: inspected.row.target_extension },
              { label: 'Reason', value: inspected.row.reason },
              { label: 'Logged at', value: formatDateTime(inspected.row.created_at) },
            ]}
          />

          <Stack gap={8}>
            <Text variant="label" tone="primary">
              Transfer summary
            </Text>
            <Text as="p" tone="secondary" dir="auto">
              {inspected.row.summary}
            </Text>
          </Stack>

          {inspected.row.steps_tried.length > 0 && (
            <Stack gap={12}>
              <SectionHeader
                title="Troubleshooting steps attempted"
                count={inspected.row.steps_tried.length}
                level={3}
              />
              <Stepper
                orientation="vertical"
                current={inspected.row.steps_tried.length}
                steps={inspected.row.steps_tried.map((st, idx) => ({
                  label: `Step ${st.step_number ?? idx + 1}`,
                  description: st.instruction_en || st.instruction_ar || st.status || 'Attempted',
                }))}
              />
            </Stack>
          )}
        </Stack>
      )}

      {inspected?.kind === 'ticket' && (
        <Stack gap={16}>
          <DetailList
            layout="columns"
            items={[
              {
                label: 'Call ID',
                value: <CopyValue value={inspected.row.call_id} label="Call ID" />,
              },
              { label: 'SOP title', value: inspected.row.sop_title || inspected.row.sop_id },
              {
                label: 'Progress',
                value: `${inspected.row.steps_completed} / ${inspected.row.total_steps} steps`,
              },
              { label: 'Logged at', value: formatDateTime(inspected.row.created_at) },
            ]}
          />
          <Stack gap={8}>
            <Text variant="label" tone="primary">
              Resolution notes
            </Text>
            <Text as="p" tone="secondary" dir="auto">
              {inspected.row.notes || 'No extra notes recorded.'}
            </Text>
          </Stack>
        </Stack>
      )}
    </SidePanel>
  )

  return (
    <Tabs
      value={activeTab}
      onValueChange={(value) => {
        setInspected(null)
        setParams(value === 'tickets' ? { tab: 'tickets' } : {})
      }}
      asChild
    >
      <Page aside={sidePanel}>
        <PageHeader
          title="Handoffs & tickets"
          description={
            handoffsData && ticketsData
              ? `${plural(handoffsData.length, 'handoff')} · ${plural(ticketsData.length, 'troubleshooting ticket')}`
              : error
                ? 'Could not load escalation records'
                : 'Loading handoffs and troubleshooting tickets…'
          }
          actions={
            <Button
              variant="secondary"
              icon={<IconRefresh />}
              loading={refreshing}
              onClick={() => void loadAll(true)}
            >
              Refresh
            </Button>
          }
          tabs={
            <TabList>
              <Tab value="handoffs" count={handoffs.length > 0 ? handoffs.length : undefined}>
                Handoffs
              </Tab>
              <Tab value="tickets" count={tickets.length > 0 ? tickets.length : undefined}>
                Troubleshooting tickets
              </Tab>
            </TabList>
          }
        />

        <PageContent>
          <TabPanel value="handoffs">
            <DataTable
              aria-label="Human handoff escalations"
              density="comfortable"
              columns={handoffColumns}
              data={filteredHandoffs}
              getRowId={(r) => r.handoff_code}
              loading={loading}
              refreshing={refreshing}
              pagination
              activeRowId={inspected?.kind === 'handoff' ? inspected.row.handoff_code : null}
              onRowClick={(row) => setInspected({ kind: 'handoff', row })}
              rowContextMenu={(row) => (
                <ContextMenuItem
                  icon={<IconView />}
                  onSelect={() => setInspected({ kind: 'handoff', row })}
                >
                  View details
                </ContextMenuItem>
              )}
              toolbar={
                <Stack direction="horizontal" gap={8} align="center" wrap>
                  <SearchInput
                    id="handoffs-search"
                    name="handoffs_search"
                    aria-label="Search handoffs"
                    placeholder="Search code, extension, reason…"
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
                      <DropdownMenuLabel>Transfer mode</DropdownMenuLabel>
                      {(['simulated', 'sip_refer'] as const).map((m) => (
                        <DropdownMenuCheckboxItem
                          key={m}
                          checked={modeFilter.includes(m)}
                          onCheckedChange={(on) =>
                            setModeFilter((prev) => (on ? [...prev, m] : prev.filter((x) => x !== m)))
                          }
                        >
                          {m === 'sip_refer' ? 'SIP REFER' : 'Simulated'}
                        </DropdownMenuCheckboxItem>
                      ))}
                    </DropdownMenuContent>
                  </DropdownMenu>
                </Stack>
              }
              filters={
                modeFilter.length > 0 && (
                  <>
                    {modeFilter.map((m) => (
                      <Chip
                        key={m}
                        field="Mode"
                        onRemove={() => setModeFilter((prev) => prev.filter((x) => x !== m))}
                      >
                        {m === 'sip_refer' ? 'SIP REFER' : 'Simulated'}
                      </Chip>
                    ))}
                    <Link
                      size="small"
                      href="#"
                      onClick={(e) => {
                        e.preventDefault()
                        setModeFilter([])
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
                    title="Could not load handoffs"
                    description={error}
                    primaryAction={
                      <Button size="small" onClick={() => void loadAll(true)}>
                        Retry
                      </Button>
                    }
                  />
                ) : query.trim() || modeFilter.length > 0 ? (
                  <EmptyState
                    type="no-results"
                    title={
                      modeFilter.length > 0 && query.trim()
                        ? `No filtered handoffs match “${query.trim()}”`
                        : modeFilter.length > 0
                          ? 'No handoffs match these filters'
                          : `No handoffs match “${query.trim()}”`
                    }
                    primaryAction={
                      <Button
                        variant="secondary"
                        size="small"
                        onClick={() => {
                          setQuery('')
                          setModeFilter([])
                        }}
                      >
                        {modeFilter.length > 0 && query.trim()
                          ? 'Clear search and filters'
                          : modeFilter.length > 0
                            ? 'Clear filters'
                            : 'Clear search'}
                      </Button>
                    }
                  />
                ) : (
                  <EmptyState
                    type="first-use"
                    title="No human handoffs logged yet"
                    description="Simulated WebRTC handoffs and VoIP SIP REFER transfers appear here."
                    primaryAction={
                      <Button size="small" asChild>
                        <RouterLink to="/">Go to Voice console</RouterLink>
                      </Button>
                    }
                  />
                )
              }
            />
          </TabPanel>

          <TabPanel value="tickets">
            <DataTable
              aria-label="Troubleshooting tickets"
              density="comfortable"
              columns={ticketColumns}
              data={filteredTickets}
              getRowId={(r) => r.ticket_code}
              loading={loading}
              refreshing={refreshing}
              pagination
              activeRowId={inspected?.kind === 'ticket' ? inspected.row.ticket_code : null}
              onRowClick={(row) => setInspected({ kind: 'ticket', row })}
              rowContextMenu={(row) => (
                <ContextMenuItem
                  icon={<IconView />}
                  onSelect={() => setInspected({ kind: 'ticket', row })}
                >
                  View details
                </ContextMenuItem>
              )}
              toolbar={
                <Stack direction="horizontal" gap={8} align="center" wrap>
                  <SearchInput
                    id="tickets-search"
                    name="tickets_search"
                    aria-label="Search tickets"
                    placeholder="Search ticket code, SOP, notes…"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    onClear={() => setQuery('')}
                    width={280}
                  />
                  {ticketStatuses.length > 0 && (
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <Button variant="secondary" icon={<IconFilter />}>
                          Filters
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent>
                        <DropdownMenuLabel>Status</DropdownMenuLabel>
                        {ticketStatuses.map((st) => (
                          <DropdownMenuCheckboxItem
                            key={st}
                            checked={ticketStatusFilter.includes(st)}
                            onCheckedChange={(on) =>
                              setTicketStatusFilter((prev) =>
                                on ? [...prev, st] : prev.filter((x) => x !== st),
                              )
                            }
                          >
                            {st}
                          </DropdownMenuCheckboxItem>
                        ))}
                      </DropdownMenuContent>
                    </DropdownMenu>
                  )}
                </Stack>
              }
              filters={
                ticketStatusFilter.length > 0 && (
                  <>
                    {ticketStatusFilter.map((st) => (
                      <Chip
                        key={st}
                        field="Status"
                        onRemove={() =>
                          setTicketStatusFilter((prev) => prev.filter((x) => x !== st))
                        }
                      >
                        {st}
                      </Chip>
                    ))}
                    <Link
                      size="small"
                      href="#"
                      onClick={(e) => {
                        e.preventDefault()
                        setTicketStatusFilter([])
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
                    title="Could not load troubleshooting tickets"
                    description={error}
                    primaryAction={
                      <Button size="small" onClick={() => void loadAll(true)}>
                        Retry
                      </Button>
                    }
                  />
                ) : query.trim() || ticketStatusFilter.length > 0 ? (
                  <EmptyState
                    type="no-results"
                    title={
                      ticketStatusFilter.length > 0 && query.trim()
                        ? `No filtered tickets match “${query.trim()}”`
                        : ticketStatusFilter.length > 0
                          ? 'No tickets match these filters'
                          : `No tickets match “${query.trim()}”`
                    }
                    primaryAction={
                      <Button
                        variant="secondary"
                        size="small"
                        onClick={() => {
                          setQuery('')
                          setTicketStatusFilter([])
                        }}
                      >
                        {ticketStatusFilter.length > 0 && query.trim()
                          ? 'Clear search and filters'
                          : ticketStatusFilter.length > 0
                            ? 'Clear filters'
                            : 'Clear search'}
                      </Button>
                    }
                  />
                ) : (
                  <EmptyState
                    type="first-use"
                    title="No troubleshooting tickets yet"
                    description="Guided SOP workflows create tickets here as callers confirm steps."
                    primaryAction={
                      <Button size="small" asChild>
                        <RouterLink to="/">Go to Voice console</RouterLink>
                      </Button>
                    }
                  />
                )
              }
            />
          </TabPanel>
        </PageContent>
      </Page>
    </Tabs>
  )
}
