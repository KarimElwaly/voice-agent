import React from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'

import '@fontsource/poppins/600.css'
import '@fontsource/cabin/400.css'
import '@fontsource/cabin/500.css'
import '@fontsource/cabin/600.css'
import '@fontsource/jetbrains-mono/400.css'

import '@vertowave-products/tokens/css'
import '@vertowave-products/ui/styles.css'
import './app.css'

import { TooltipProvider, ToastProvider } from '@vertowave-products/ui'
import { App } from './App'

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <TooltipProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </TooltipProvider>
    </BrowserRouter>
  </React.StrictMode>,
)

