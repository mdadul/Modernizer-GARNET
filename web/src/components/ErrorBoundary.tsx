import { Component, type ErrorInfo, type ReactNode } from 'react'

import { Button } from '@/components/ui/button'

type Props = { children: ReactNode }
type State = { error: Error | null }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  override componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Dashboard error boundary:', error, info.componentStack)
  }

  override render() {
    if (this.state.error) {
      const msg = this.state.error.message
      return (
        <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-zinc-950 p-8 text-center text-zinc-100">
          <h1 className="text-lg font-semibold">Something broke</h1>
          <p className="max-w-md text-sm text-zinc-400">{msg}</p>
          <div className="flex flex-wrap justify-center gap-2">
            <Button type="button" onClick={() => window.location.reload()}>
              Reload page
            </Button>
            <Button
              type="button"
              variant="secondary"
              onClick={() => void navigator.clipboard.writeText(msg)}
            >
              Copy error
            </Button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}
