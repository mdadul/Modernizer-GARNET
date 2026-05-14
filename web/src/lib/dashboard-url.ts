export const DASHBOARD_TABS = ['overview', 'patterns', 'agent', 'analysis', 'board'] as const
export type DashboardTab = (typeof DASHBOARD_TABS)[number]

export function normalizeDashboardTab(raw: string | null): DashboardTab {
  if (raw && (DASHBOARD_TABS as readonly string[]).includes(raw)) {
    return raw as DashboardTab
  }
  return 'overview'
}
