import React from 'react'
import { Link as RouterLink } from 'react-router-dom'
import { Button, EmptyState, Page, PageContent, PageHeader, useDocumentTitle } from '@vertowave-products/ui'

export function NotFound() {
  useDocumentTitle('Page not found · Bilingual Support Agent')

  return (
    <Page>
      <PageHeader title="Page not found" />
      <PageContent>
        <EmptyState
          type="error"
          bordered
          title="We could not find that page"
          description="Use the navigation sidebar or return to the Voice console."
          primaryAction={
            <Button asChild>
              <RouterLink to="/">Go to Voice console</RouterLink>
            </Button>
          }
        />
      </PageContent>
    </Page>
  )
}

