import { Component, type ReactNode } from 'react'

/** If showing something ever throws, say so and offer a way back instead of leaving a blank page. */
export class Crash extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false }

  static getDerivedStateFromError() {
    return { broken: true }
  }

  render() {
    if (!this.state.broken) return this.props.children
    return (
      <main className="crash">
        <p className="error" role="alert">Something went wrong in this page. Your plot was not saved.</p>
        <button onClick={() => location.reload()}>Reload the page</button>
      </main>
    )
  }
}
