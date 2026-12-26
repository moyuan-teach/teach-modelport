import { Outlet, useLocation } from 'react-router-dom'
import { Sidebar } from './Sidebar'
import { Header } from './Header'
import { SectionNavigation } from './SectionNavigation'
import { SetupJourney } from '@/features/dashboard/SetupJourney'
import { CommandPalette } from '@/components/shared/CommandPalette'
import { Toaster } from 'sonner'
import { useEffect, useRef, useState } from 'react'

function useIsMobile() {
  const [isMobile, setIsMobile] = useState(() => window.matchMedia('(max-width: 1023px)').matches)
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 1023px)')
    const handler = (e: MediaQueryListEvent) => setIsMobile(e.matches)
    mq.addEventListener('change', handler)
    return () => mq.removeEventListener('change', handler)
  }, [])
  return isMobile
}

export function AppLayout() {
  const isMobile = useIsMobile()
  const { pathname } = useLocation()
  const main = useRef<HTMLElement>(null)

  useEffect(() => {
    main.current?.scrollTo({ top: 0, left: 0 })
  }, [pathname])

  return (
    <div className="flex h-dvh overflow-hidden bg-background">
      <a
        href="#main-content"
        className="fixed left-3 top-3 z-[100] -translate-y-20 rounded-md bg-primary px-3 py-2 text-sm font-medium text-primary-foreground shadow-lg transition-transform focus:translate-y-0"
      >
        跳到主要内容
      </a>
      {!isMobile && <Sidebar />}

      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <Header isMobile={isMobile} />
        <main
          ref={main}
          id="main-content"
          tabIndex={-1}
          className="flex-1 overflow-y-auto py-4 outline-none sm:py-6 lg:py-7"
        >
          <div className="workspace-frame pb-6">
            <SectionNavigation />
            <SetupJourney />
            <Outlet />
          </div>
        </main>
      </div>

      <CommandPalette />
      <Toaster
        position="top-right"
        toastOptions={{
          className: 'text-sm',
          duration: 4000,
        }}
        richColors
        closeButton
      />
    </div>
  )
}
