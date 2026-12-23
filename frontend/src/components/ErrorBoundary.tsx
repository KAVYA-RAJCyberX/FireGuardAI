import React from 'react';
import { AlertTriangle, RefreshCw } from 'lucide-react';

interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  state: State = { hasError: false, message: '' };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error?.message || 'Unexpected application error.' };
  }

  render() {
    if (this.state.hasError) {
      return (
        <main className="min-h-screen bg-navy-950 text-white flex items-center justify-center p-6">
          <div className="max-w-md w-full bg-white text-slate-900 rounded-2xl p-8 shadow-xl text-center space-y-4">
            <div className="h-12 w-12 rounded-full bg-red-100 text-red-600 flex items-center justify-center mx-auto">
              <AlertTriangle className="h-6 w-6" />
            </div>
            <h1 className="text-xl font-bold">500 — Something Went Wrong</h1>
            <p className="text-sm text-slate-600">{this.state.message}</p>
            <button onClick={() => window.location.reload()} className="btn-primary mx-auto">
              <RefreshCw className="h-4 w-4" /> Reload Application
            </button>
          </div>
        </main>
      );
    }
    return this.props.children;
  }
}
