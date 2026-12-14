import { Component } from 'react'
import posthog from 'posthog-js'
import ErrorFallback from './components/ErrorFallback.jsx'
import { reportReactBoundaryError } from './clientErrorReporting.js'

export class ErrorBoundary extends Component {
  state = { hasError: false, error: null }

  static getDerivedStateFromError(error) {
    return { hasError: true, error }
  }

  componentDidCatch(error, info) {
    console.error('ErrorBoundary caught:', error, info)
    try {
      if (typeof posthog.captureException === 'function') {
        posthog.captureException(error, { extra: { componentStack: info?.componentStack } })
      }
    } catch {
      /* PostHog no inicializado o bloqueado por extensión */
    }
    try {
      reportReactBoundaryError(error, info)
    } catch {
      /* no bloquear render de fallback */
    }
  }

  handleReload = () => {
    window.location.reload()
  }

  render() {
    if (this.state.hasError) {
      return <ErrorFallback error={this.state.error} onReload={this.handleReload} />
    }
    return this.props.children
  }
}
