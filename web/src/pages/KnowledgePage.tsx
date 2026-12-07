import React from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Accordion,
  AccordionItem,
  Alert,
  Button,
  ChipGroup,
  DetailList,
  EmptyState,
  Page,
  PageContent,
  PageHeader,
  SearchInput,
  Stack,
  Stepper,
  Tab,
  TabList,
  TabPanel,
  Tabs,
  Text,
  useDocumentTitle,
} from '@vertowave-products/ui'
import { IconFileText, IconInfo, IconRefresh } from '@vertowave-products/icons'
import { fetchFaqs, fetchSops } from '../api'
import type { FaqItem, SopDocument } from '../types'

const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`

export function KnowledgePage() {
  useDocumentTitle('SOPs & FAQs · Bilingual Support Agent')

  const [params, setParams] = useSearchParams()
  const activeTab = params.get('tab') === 'faqs' ? 'faqs' : 'sops'

  const [sopsData, setSopsData] = React.useState<SopDocument[] | null>(null)
  const [faqsData, setFaqsData] = React.useState<FaqItem[] | null>(null)
  const [refreshing, setRefreshing] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [query, setQuery] = React.useState('')

  const sops = sopsData ?? []
  const faqs = faqsData ?? []

  const loadKnowledge = React.useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true)
    try {
      const [sopList, faqList] = await Promise.all([fetchSops(), fetchFaqs()])
      setSopsData(sopList)
      setFaqsData(faqList)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load knowledge files')
    } finally {
      setRefreshing(false)
    }
  }, [])

  React.useEffect(() => {
    void loadKnowledge(false)
  }, [loadKnowledge])

  const normalizeSearch = (text: string) => text.toLowerCase().replace(/[-_\s]+/g, '')

  const filteredSops = React.useMemo(() => {
    const raw = query.trim().toLowerCase()
    if (!raw) return sops
    const normQ = normalizeSearch(raw)
    return sops.filter((s) => {
      const hay = [s.id, s.title_en, s.title_ar, ...s.triggers].join(' ').toLowerCase()
      return hay.includes(raw) || normalizeSearch(hay).includes(normQ)
    })
  }, [sops, query])

  const filteredFaqs = React.useMemo(() => {
    const raw = query.trim().toLowerCase()
    if (!raw) return faqs
    const normQ = normalizeSearch(raw)
    return faqs.filter((f) => {
      const hay = [f.id, f.question_en, f.question_ar, f.answer_en, f.answer_ar, ...f.keywords]
        .join(' ')
        .toLowerCase()
      return hay.includes(raw) || normalizeSearch(hay).includes(normQ)
    })
  }, [faqs, query])

  return (
    <Tabs
      value={activeTab}
      onValueChange={(value) => setParams(value === 'faqs' ? { tab: 'faqs' } : {})}
      asChild
    >
      <Page>
        <PageHeader
          title="SOPs & FAQs"
          description={
            sopsData && faqsData
              ? `${plural(sopsData.length, 'troubleshooting SOP')} · ${plural(faqsData.length, 'FAQ article')} loaded`
              : error
                ? 'Could not load knowledge files'
                : 'Loading bilingual troubleshooting guides and FAQ entries…'
          }
          actions={
            <Button
              variant="secondary"
              icon={<IconRefresh />}
              loading={refreshing}
              onClick={() => void loadKnowledge(true)}
            >
              Reload
            </Button>
          }
          tabs={
            <TabList>
              <Tab value="sops" count={sops.length > 0 ? sops.length : undefined}>
                Troubleshooting SOPs
              </Tab>
              <Tab value="faqs" count={faqs.length > 0 ? faqs.length : undefined}>
                General FAQs
              </Tab>
            </TabList>
          }
        />

        <PageContent gap={16}>
          <SearchInput
            id="knowledge-search"
            name="knowledge_search"
            aria-label="Search SOPs and FAQs"
            placeholder="Search English or Arabic titles, keywords, triggers…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onClear={() => setQuery('')}
            width={360}
          />

          <TabPanel value="sops">
            {error ? (
              <EmptyState
                type="error"
                bordered
                title="Could not load SOP playbooks"
                description={error}
                primaryAction={
                  <Button size="small" onClick={() => void loadKnowledge(true)}>
                    Retry
                  </Button>
                }
              />
            ) : filteredSops.length === 0 ? (
              <EmptyState
                type="no-results"
                bordered
                title={`No SOPs match “${query}”`}
                description="Clear the search term to view all loaded troubleshooting playbooks."
                primaryAction={
                  <Button variant="secondary" size="small" onClick={() => setQuery('')}>
                    Clear search
                  </Button>
                }
              />
            ) : (
              <Accordion variant="separated" multiple defaultValue={sops.slice(0, 1).map((s) => s.id)}>
                {filteredSops.map((sop) => (
                  <AccordionItem
                    key={sop.id}
                    value={sop.id}
                    icon={<IconFileText />}
                    title={sop.title_en}
                    subtitle={sop.title_ar}
                    meta={`${sop.total_steps} steps`}
                  >
                    <Stack gap={16}>
                      <DetailList
                        layout="columns"
                        items={[
                          {
                            label: 'SOP ID',
                            value: (
                              <Text variant="caption" mono>
                                {sop.id}
                              </Text>
                            ),
                          },
                          {
                            label: 'Triggers',
                            value: <ChipGroup items={sop.triggers} max={6} />,
                          },
                        ]}
                      />

                      <Stepper
                        orientation="vertical"
                        current={sop.steps.length}
                        steps={sop.steps.map((st) => ({
                          label: `Step ${st.step_number}`,
                          description: (
                            <Stack gap={4}>
                              <Text as="p" tone="primary" dir="rtl">
                                {st.instruction_ar}
                              </Text>
                              <Text as="p" tone="secondary">
                                {st.instruction_en}
                              </Text>
                            </Stack>
                          ),
                        }))}
                      />

                      {sop.escalation_note && (
                        <Alert type="info" fullWidth title="Escalation rule">
                          {sop.escalation_note}
                        </Alert>
                      )}
                    </Stack>
                  </AccordionItem>
                ))}
              </Accordion>
            )}
          </TabPanel>

          <TabPanel value="faqs">
            {error ? (
              <EmptyState
                type="error"
                bordered
                title="Could not load FAQ knowledge base"
                description={error}
                primaryAction={
                  <Button size="small" onClick={() => void loadKnowledge(true)}>
                    Retry
                  </Button>
                }
              />
            ) : filteredFaqs.length === 0 ? (
              <EmptyState
                type="no-results"
                bordered
                title={`No FAQs match “${query}”`}
                description="Clear the search filter to browse all Arabic & English FAQ answers."
                primaryAction={
                  <Button variant="secondary" size="small" onClick={() => setQuery('')}>
                    Clear search
                  </Button>
                }
              />
            ) : (
              <Accordion variant="grouped" multiple>
                {filteredFaqs.map((faq) => (
                  <AccordionItem
                    key={faq.id}
                    value={faq.id}
                    icon={<IconInfo />}
                    title={faq.question_en}
                    subtitle={faq.question_ar}
                    meta={faq.id}
                  >
                    <Stack gap={12}>
                      <DetailList
                        layout="columns"
                        items={[
                          {
                            label: 'Keywords',
                            value: <ChipGroup items={faq.keywords} max={6} />,
                          },
                        ]}
                      />
                      <Stack gap={4}>
                        <Text variant="label" tone="tertiary">
                          Arabic response
                        </Text>
                        <Text as="p" tone="primary" dir="rtl">
                          {faq.answer_ar}
                        </Text>
                      </Stack>
                      <Stack gap={4}>
                        <Text variant="label" tone="tertiary">
                          English response
                        </Text>
                        <Text as="p" tone="secondary">
                          {faq.answer_en}
                        </Text>
                      </Stack>
                    </Stack>
                  </AccordionItem>
                ))}
              </Accordion>
            )}
          </TabPanel>
        </PageContent>
      </Page>
    </Tabs>
  )
}
