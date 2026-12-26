import { NavLink, useLocation } from 'react-router-dom'
import { navGroupsForRole } from '@/lib/constants'
import { useAuthStore } from '@/stores'
import { cn } from '@/lib/utils'

export function SectionNavigation() {
  const role = useAuthStore((state) => state.currentUser?.role)
  const { pathname } = useLocation()
  const group = navGroupsForRole(role).find((candidate) => candidate.items.some((item) => pathname === item.path || pathname.startsWith(`${item.path}/`)))
  if (!group || group.items.length < 2) return null
  return (
    <nav aria-label={`${group.label}页面`} className="mb-5 flex flex-wrap gap-x-1 border-b sm:gap-x-4">
      {group.items.map((item) => (
        <NavLink key={item.path} to={item.path} className={({ isActive }) => cn(
          '-mb-px shrink-0 border-b-2 px-1.5 py-2.5 text-sm transition-colors sm:px-3',
          isActive ? 'border-primary font-semibold text-primary' : 'border-transparent text-muted-foreground hover:border-muted-foreground/40 hover:text-foreground',
        )}>{item.label}</NavLink>
      ))}
    </nav>
  )
}
