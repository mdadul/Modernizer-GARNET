---
name: Fix Analysis Tab Removal
overview: The `analysis` tab was removed from the dashboard but two places still try to navigate to it. The broken link in the "Getting started" journey is what prevents users from discovering tasks, because clicking "Go to Analysis →" silently lands back on Overview instead of leading to the Discover / Worker controls in the Agent tab.
todos:
  - id: fix-overview-tab
    content: "Update OverviewTab.tsx: change analyze journey step from actionTab:'analysis' to actionTab:'agent', update label and description"
    status: completed
  - id: fix-test
    content: Remove the failing 'analysis' assertion from dashboard-url.test.ts
    status: completed
  - id: fix-pattern-editor-copy
    content: "Update stale copy in PatternEditor.tsx description: 'streamed into live analysis' → 'used by discover and worker agents'"
    status: completed
isProject: false
---

# Fix: Restore Pipeline Access After Analysis Tab Removal

## Root Cause

`analysis` was removed from `DASHBOARD_TABS` in [`web/src/lib/dashboard-url.ts`](web/src/lib/dashboard-url.ts), so `normalizeDashboardTab('analysis')` now returns `'overview'`. Two things break:

1. **`OverviewTab.tsx` — broken journey step**: The "Getting started" checklist has a step `id: 'analyze'` with `actionTab: 'analysis'` and button label "Go to Analysis →". Clicking it calls `onTabChange('analysis')` which normalizes to `'overview'` — a no-op. Users who follow this flow never reach the Discover / Worker controls.

2. **`dashboard-url.test.ts` — failing test**: `expect(normalizeDashboardTab('analysis')).toBe('analysis')` now fails (returns `'overview'`).

The Agent tab already has a "Discover only" button that does what the old Analysis tab did (populates the backlog). The fix is to redirect the journey step to the Agent tab and clean up the stale test.

## Changes

### 1. [`web/src/features/overview/OverviewTab.tsx`](web/src/features/overview/OverviewTab.tsx)

Update the `analyze` step in `JOURNEY_STEPS` (lines 44–50):

```ts
// BEFORE
{
  id: 'analyze',
  label: 'Run live analysis',
  desc: 'Stream discovery to find legacy findings in your codebase.',
  done: (r) => Boolean(r.backlog_path),
  action: 'Go to Analysis',
  actionTab: 'analysis',
},

// AFTER
{
  id: 'analyze',
  label: 'Run discovery',
  desc: 'Use the Agent tab → "Discover only" to scan the codebase and populate the backlog.',
  done: (r) => Boolean(r.backlog_path),
  action: 'Go to Agent',
  actionTab: 'agent',
},
```

### 2. [`web/src/lib/dashboard-url.test.ts`](web/src/lib/dashboard-url.test.ts)

Remove the stale `analysis` assertion from the "preserves allowlisted tabs" test (line 17):

```ts
// Remove this line:
expect(normalizeDashboardTab('analysis')).toBe('analysis')
```

### 3. [`web/src/features/patterns/PatternEditor.tsx`](web/src/features/patterns/PatternEditor.tsx) _(minor copy fix)_

Update the stale description on line 77 from "streamed into live analysis" to "used by discover and worker agents":

```ts
// BEFORE
This text is streamed into live analysis so operators and agents share...

// AFTER
This text is used by discover and worker agents so operators and agents share...
```

## No backend changes needed

`run_discover` (called by Agent tab → "Discover only") already populates the backlog exactly as the old Analysis tab did. `run_worker` picks those tasks up. The pipeline works end-to-end once the UI navigation is fixed.
