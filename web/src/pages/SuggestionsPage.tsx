import React from 'react'
import { Link as RouterLink } from 'react-router-dom'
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
  SidePanel,
  Stack,
  Text,
  formatDateTime,
  useDocumentTitle,
} from '@vertowave-products/ui'
import { IconFilter, IconMore, IconRefresh, IconView } from '@vertowave-products/icons'
import { fetchSuggestions, languageLabel, statusBadgeTone } from '../api'
import { useVoiceConsole } from '../components/VoiceConsoleContext'
import type { SuggestionRecord } from '../types'

const DEFAULT_PRIORITIES = ['low', 'normal', 'medium', 'high'] as const
const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`

export function SuggestionsPage() {
  useDocumentTitle('Suggestions · Bilingual Support Agent')

  const { dataVersion } = useVoiceConsole()
  const [itemsData, setItemsData] = React.useState<SuggestionRecord[] | null>(null)
  const [refreshing, setRefreshing] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [query, setQuery] = React.useState('')
  const [categoryFilter, setCategoryFilter] = React.useState<string[]>([])
  const [priorityFilter, setPriorityFilter] = React.useState<string[]>([])
  const [webhookFilter, setWebhookFilter] = React.useState<string[]>([])
  const [selected, setSelected] = React.useState<SuggestionRecord | null>(null)

  const items = itemsData ?? []
  const loading = itemsData === null && !error

  const loadData = React.useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true)
    try {
      const data = await fetchSuggestions()
      setItemsData(data)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load suggestions')
    } finally {
      setRefreshing(false)
    }
  }, [])

  React.useEffect(() => {
    void loadData(false)
  }, [loadData, dataVersion])

  const categories = React.useMemo(
    () => Array.from(new Set(items.map((x) => x.category).filter(Boolean))).sort(),
    [items],
  )
  const priorities = React.useMemo(
    () => Array.from(new Set([...DEFAULT_PRIORITIES, ...items.map((x) => x.priority).filter(Boolean)])),
    [items],
  )
  const webhooks = React.useMemo(
    () => Array.from(new Set(items.map((x) => x.webhook_status).filter(Boolean))).sort(),
    [items],
  )

  const toggleItem = (
    setter: React.Dispatch<React.SetStateAction<string[]>>,
    value: string,
    checked: boolean,
  ) => {
    setter((prev) => (checked ? [...prev, value] : prev.filter((x) => x !== value)))
  }

  const hasFilters =
    categoryFilter.length > 0 || priorityFilter.length > 0 || webhookFilter.length > 0

  const filtered = React.useMemo(() => {
    const q = query.trim().toLowerCase()
    return items.filter((item) => {
      if (categoryFilter.length > 0 && !categoryFilter.includes(item.category)) return false
      if (priorityFilter.length > 0 && !priorityFilter.includes(item.priority)) return false
      if (webhookFilter.length > 0 && !webhookFilter.includes(item.webhook_status)) return false
      if (!q) return true
      return [item.suggestion_code, item.category, item.summary, item.details, item.call_id]
        .join(' ')
        .toLowerCase()
        .includes(q)
    })
  }, [items, categoryFilter, priorityFilter, webhookFilter, query])

  const columns = React.useMemo<DataTableColumn<SuggestionRecord>[]>(
    () => [
      {
        id: 'suggestion',
        header: 'Suggestion',
        type: 'device',
        grow: true,
        minWidth: 220,
        accessor: 'summary',
        cell: (row) => (
          <Stack gap={2}>
            <Text variant="label" tone="primary" dir="auto" lines={1}>
              {row.summary}
            </Text>
            <Text variant="caption" tone="tertiary" dir="auto" lines={1}>
              {row.suggestion_code} · {row.details}
            </Text>
          </Stack>
        ),
        sortable: true,
      },
      {
        id: 'category',
        header: 'Category',
        type: 'status',
        width: 112,
        accessor: 'category',
        cell: (row) => <Badge status="info">{row.category}</Badge>,
        sortable: true,
      },
      {
        id: 'language',
        header: 'Language',
        type: 'text',
        width: 112,
        hideable: true,
        accessor: 'language',
        cell: (row) => <Text variant="caption">{languageLabel(row.language)}</Text>,
      },
      {
        id: 'priority',
        header: 'Priority',
        type: 'status',
        width: 112,
        accessor: 'priority',
        cell: (row) => <Badge status={statusBadgeTone(row.priority)}>{row.priority}</Badge>,
        sortable: true,
      },
      {
        id: 'webhook',
        header: 'Webhook',
        type: 'status',
        width: 112,
        hideable: true,
        accessor: 'webhook_status',
        cell: (row) => (
          <Badge status={statusBadgeTone(row.webhook_status)}>{row.webhook_status}</Badge>
        ),
      },
      {
        id: 'created',
        header: 'Logged',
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
                aria-label={`Actions for ${row.suggestion_code}`}
              />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem icon={<IconView />} onSelect={() => setSelected(row)}>
                View details
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        ),
      },
    ],
    [],
  )

  return (
    <Page
      aside={
        <SidePanel
          open={Boolean(selected)}
          onOpenChange={(open) => {
            if (!open) setSelected(null)
          }}
          mode="auto"
          width={480}
          title={selected?.suggestion_code ?? 'Suggestion details'}
          meta={
            selected
              ? [
                  <Badge key="cat" status="info">
                    {selected.category}
                  </Badge>,
                  <Badge key="pri" status={statusBadgeTone(selected.priority)}>
                    {selected.priority}
                  </Badge>,
                ]
              : undefined
          }
        >
          {selected && (
            <Stack gap={16}>
              <DetailList
                layout="columns"
                items={[
                  {
                    label: 'Call ID',
                    value: <CopyValue value={selected.call_id} label="Call ID" />,
                  },
                  { label: 'Language', value: languageLabel(selected.language) },
                  {
                    label: 'Webhook',
                    value: (
                      <Badge status={statusBadgeTone(selected.webhook_status)}>
                        {selected.webhook_status}
                      </Badge>
                    ),
                  },
                  { label: 'Logged at', value: formatDateTime(selected.created_at) },
                ]}
              />
              <Stack gap={8}>
                <Text variant="label" tone="primary">
                  Summary
                </Text>
                <Text as="p" tone="primary" dir="auto">
                  {selected.summary}
                </Text>
              </Stack>
              <Stack gap={8}>
                <Text variant="label" tone="primary">
                  Caller feedback details
                </Text>
                <Text as="p" tone="secondary" dir="auto">
                  {selected.details}
                </Text>
              </Stack>
            </Stack>
          )}
        </SidePanel>
      }
    >
      <PageHeader
        title="Suggestions"
        description={
          itemsData
            ? `${plural(itemsData.length, 'caller suggestion')} logged from voice sessions`
            : error
              ? 'Could not load suggestions'
              : 'Loading caller suggestions…'
        }
        actions={
          <Button
            variant="secondary"
            icon={<IconRefresh />}
            loading={refreshing}
            onClick={() => void loadData(true)}
          >
            Refresh
          </Button>
        }
      />

      <PageContent>
        <DataTable
          aria-label="Caller suggestions"
          density="comfortable"
          columns={columns}
          data={filtered}
          getRowId={(r) => r.suggestion_code}
          loading={loading}
          refreshing={refreshing}
          pagination
          activeRowId={selected?.suggestion_code ?? null}
          onRowClick={(row) => setSelected(row)}
          rowContextMenu={(row) => (
            <ContextMenuItem icon={<IconView />} onSelect={() => setSelected(row)}>
              View details
            </ContextMenuItem>
          )}
          toolbar={
            <Stack direction="horizontal" gap={8} align="center" wrap>
              <SearchInput
                id="suggestions-search"
                name="suggestions_search"
                aria-label="Search suggestions"
                placeholder="Search code, category, summary…"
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
                  {categories.length > 0 && (
                    <>
                      <DropdownMenuLabel>Category</DropdownMenuLabel>
                      {categories.map((cat) => (
                        <DropdownMenuCheckboxItem
                          key={cat}
                          checked={categoryFilter.includes(cat)}
                          onCheckedChange={(on) => toggleItem(setCategoryFilter, cat, Boolean(on))}
                          description={`${items.filter((i) => i.category === cat).length} items`}
                        >
                          {cat}
                        </DropdownMenuCheckboxItem>
                      ))}
                    </>
                  )}
                  <DropdownMenuLabel>Priority</DropdownMenuLabel>
                  {priorities.map((p) => (
                    <DropdownMenuCheckboxItem
                      key={p}
                      checked={priorityFilter.includes(p)}
                      onCheckedChange={(on) => toggleItem(setPriorityFilter, p, Boolean(on))}
                      description={`${items.filter((i) => i.priority === p).length} items`}
                    >
                      {p}
                    </DropdownMenuCheckboxItem>
                  ))}
                  {webhooks.length > 0 && (
                    <>
                      <DropdownMenuLabel>Webhook</DropdownMenuLabel>
                      {webhooks.map((w) => (
                        <DropdownMenuCheckboxItem
                          key={w}
                          checked={webhookFilter.includes(w)}
                          onCheckedChange={(on) => toggleItem(setWebhookFilter, w, Boolean(on))}
                          description={`${items.filter((i) => i.webhook_status === w).length} items`}
                        >
                          {w}
                        </DropdownMenuCheckboxItem>
                      ))}
                    </>
                  )}
                </DropdownMenuContent>
              </DropdownMenu>
            </Stack>
          }
          filters={
            hasFilters && (
              <>
                {categoryFilter.map((c) => (
                  <Chip
                    key={`cat-${c}`}
                    field="Category"
                    onRemove={() => toggleItem(setCategoryFilter, c, false)}
                  >
                    {c}
                  </Chip>
                ))}
                {priorityFilter.map((p) => (
                  <Chip
                    key={`pri-${p}`}
                    field="Priority"
                    onRemove={() => toggleItem(setPriorityFilter, p, false)}
                  >
                    {p}
                  </Chip>
                ))}
                {webhookFilter.map((w) => (
                  <Chip
                    key={`wh-${w}`}
                    field="Webhook"
                    onRemove={() => toggleItem(setWebhookFilter, w, false)}
                  >
                    {w}
                  </Chip>
                ))}
                <Link
                  size="small"
                  href="#"
                  onClick={(e) => {
                    e.preventDefault()
                    setCategoryFilter([])
                    setPriorityFilter([])
                    setWebhookFilter([])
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
                title="Could not load suggestions"
                description={error}
                primaryAction={
                  <Button size="small" onClick={() => void loadData(true)}>
                    Retry
                  </Button>
                }
              />
            ) : query.trim() || hasFilters ? (
              <EmptyState
                type="no-results"
                title={
                  query.trim() && hasFilters
                    ? `No filtered suggestions match “${query.trim()}”`
                    : hasFilters
                      ? 'No suggestions match these filters'
                      : `No suggestions match “${query.trim()}”`
                }
                description="Clear active filters or adjust your search text."
                primaryAction={
                  <Button
                    variant="secondary"
                    size="small"
                    onClick={() => {
                      setQuery('')
                      setCategoryFilter([])
                      setPriorityFilter([])
                      setWebhookFilter([])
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
                title="No suggestions logged yet"
                description="Callers who share product ideas or feedback in Arabic or English appear here automatically."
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
