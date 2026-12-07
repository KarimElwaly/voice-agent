import React from 'react'
import { Link as RouterLink, Route, Routes, useLocation } from 'react-router-dom'
import { AppShell, Banner, IconButton, NavItem, NavSection, Sidebar } from '@vertowave-products/ui'
import {
  IconChevronLeft,
  IconChevronRight,
  IconFileText,
  IconHistory,
  IconPhone,
  IconStickyNote,
  IconUsers,
} from '@vertowave-products/icons'
import { VoiceConsoleProvider, useVoiceConsole } from './components/VoiceConsoleContext'
import { VoiceConsole } from './pages/VoiceConsole'
import { CallsPage } from './pages/CallsPage'
import { SuggestionsPage } from './pages/SuggestionsPage'
import { HandoffsPage } from './pages/HandoffsPage'
import { KnowledgePage } from './pages/KnowledgePage'
import { NotFound } from './pages/NotFound'

function isActive(pathname: string, to: string, also: string[] = []): boolean {
  return [to, ...also].some((path) =>
    path === '/' ? pathname === '/' : pathname === path || pathname.startsWith(`${path}/`),
  )
}

function AppFrame() {
  const [collapsed, setCollapsed] = React.useState(false)
  const { pathname } = useLocation()
  const { health, healthError, callStatus } = useVoiceConsole()

  const nav = (to: string, icon: React.ReactNode, label: string, also?: string[], dot?: boolean) => (
    <NavItem asChild icon={icon} active={isActive(pathname, to, also)} dot={dot}>
      <RouterLink to={to}>{label}</RouterLink>
    </NavItem>
  )

  const offlineBanner = healthError ? (
    <Banner tone="critical">
      Backend API unreachable ({healthError}). Start the FastAPI server and Docker services to place calls.
    </Banner>
  ) : health && (!health.voicegw.reachable || !health.livekit.reachable) ? (
    <Banner tone="warning">
      One or more voice pipeline services are offline (voicegw: {health.voicegw.reachable ? 'online' : 'offline'}, LiveKit:{' '}
      {health.livekit.reachable ? 'online' : 'offline'}).
    </Banner>
  ) : undefined

  return (
    <AppShell
      banner={offlineBanner}
      sidebar={
        <Sidebar
          collapsed={collapsed}
          logo="Voice Support"
          mark="V"
          toggle={
            <IconButton
              variant="ghost"
              size="small"
              icon={collapsed ? <IconChevronRight /> : <IconChevronLeft />}
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              onClick={() => setCollapsed((c) => !c)}
            />
          }
        >
          <NavSection label="Live operations">
            {nav('/', <IconPhone />, 'Voice console', undefined, callStatus === 'connected')}
            {nav('/calls', <IconHistory />, 'Call history')}
          </NavSection>
          <NavSection label="Support queue">
            {nav('/suggestions', <IconStickyNote />, 'Suggestions')}
            {nav('/handoffs', <IconUsers />, 'Handoffs & tickets')}
            {nav('/knowledge', <IconFileText />, 'SOPs & FAQs')}
          </NavSection>
        </Sidebar>
      }
    >
      <Routes>
        <Route path="/" element={<VoiceConsole />} />
        <Route path="/calls" element={<CallsPage />} />
        <Route path="/suggestions" element={<SuggestionsPage />} />
        <Route path="/handoffs" element={<HandoffsPage />} />
        <Route path="/knowledge" element={<KnowledgePage />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </AppShell>
  )
}

export function App() {
  return (
    <VoiceConsoleProvider>
      <AppFrame />
    </VoiceConsoleProvider>
  )
}

