import { Outlet, NavLink } from 'react-router';
import { useState } from 'react';
import { useMe } from '../features/auth/hooks/useMe';
import { useLogout } from '../features/auth/hooks/useLogout';
import { useLedgerRealtimeSync } from '../hooks/useLedgerRealtimeSync';

/**
 * Protected Layout - Authenticated app shell with sidebar navigation.
 * Provides:
 * - Sidebar with navigation links
 * - Header with user menu
 * - Main content area with Outlet for nested routes
 * - Responsive mobile menu
 */
export default function ProtectedLayout() {
  const { data: user } = useMe();
  const logout = useLogout();
  useLedgerRealtimeSync({ enabled: Boolean(user) });
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);

  const navigation = [
    { path: '/', label: 'Dashboard', icon: '📊' },
    { path: '/transactions', label: 'Transacciones', icon: '💳' },
    { path: '/accounts', label: 'Cuentas', icon: '🏦' },
    { path: '/budgets', label: 'Presupuestos', icon: '📈' },
    { path: '/imports', label: 'Importar', icon: '📥' },
    { path: '/reports', label: 'Reportes', icon: '📊' },
  ];

  // The loader primes the cache with ensureQueryData, so user is available here.
  if (!user) {
    return null;
  }

  return (
    <div className="min-h-screen flex bg-paper dark:bg-paper-dark">
      {/* Mobile sidebar backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 bg-black/50 z-40 lg:hidden"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed lg:static inset-y-0 left-0 z-50 w-64 bg-paper-muted/50 border-r border-border dark:bg-paper-dark/50 dark:border-border-dark transform transition-transform duration-200 ease-in-out ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
        aria-label="Navegación principal"
      >
        <div className="flex flex-col h-full p-4">
          {/* Logo/Brand */}
          <div className="flex items-center gap-2 px-2 py-4 mb-6 border-b border-border dark:border-border-dark">
            <span className="text-2xl" aria-hidden="true">
              💰
            </span>
            <span className="text-xl font-semibold text-ink dark:text-ink-dark">Finance</span>
          </div>

          {/* Navigation links */}
          <nav className="flex-1 space-y-1" aria-label="Menú principal">
            {navigation.map(item => (
              <NavLink
                key={item.path}
                to={item.path}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-sky-light dark:bg-sky-dark/20 text-sky dark:text-sky-dark-mode'
                      : 'text-ink-muted dark:text-ink-muted-dark hover:bg-paper-muted/50 dark:hover:bg-paper-dark/50'
                  }`
                }
                onClick={() => setSidebarOpen(false)}
              >
                <span aria-hidden="true">{item.icon}</span>
                <span>{item.label}</span>
              </NavLink>
            ))}
          </nav>

          {/* User section */}
          <div className="border-t border-border dark:border-border-dark pt-4">
            <div className="flex items-center gap-3 px-2 py-2">
              <div className="w-8 h-8 rounded-full bg-sky-light dark:bg-sky-dark/20 flex items-center justify-center">
                <span className="text-sky dark:text-sky-dark-mode font-medium text-sm">
                  {user.display_name.charAt(0).toUpperCase() || 'U'}
                </span>
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-ink dark:text-ink-dark truncate">
                  {user.display_name}
                </p>
                <p className="text-xs text-ink-muted dark:text-ink-muted-dark truncate">
                  {user.email}
                </p>
              </div>
            </div>
          </div>
        </div>
      </aside>

      {/* Main content */}
      <div className="flex-1 flex flex-col min-w-0 lg:ml-0">
        {/* Top header */}
        <header className="sticky top-0 z-30 bg-paper/80 dark:bg-paper-dark/80 backdrop-blur-sm border-b border-border dark:border-border-dark">
          <div className="flex items-center justify-between h-16 px-4 lg:px-6">
            {/* Mobile menu button */}
            <button
              className="lg:hidden p-2 rounded-lg text-ink-muted hover:bg-paper-muted/50 dark:hover:bg-paper-dark/50"
              onClick={() => setSidebarOpen(true)}
              aria-label="Abrir menú"
              aria-expanded={sidebarOpen}
            >
              <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M4 6h16M4 12h16M4 18h16"
                />
              </svg>
            </button>

            {/* Page title area */}
            <div className="flex-1" />

            {/* User menu */}
            <div className="relative">
              <button
                className="flex items-center gap-2 p-2 rounded-lg hover:bg-paper-muted/50 dark:hover:bg-paper-dark/50"
                onClick={() => setUserMenuOpen(!userMenuOpen)}
                aria-expanded={userMenuOpen}
                aria-haspopup="true"
              >
                <div className="w-8 h-8 rounded-full bg-sky-light dark:bg-sky-dark/20 flex items-center justify-center">
                  <span className="text-sky dark:text-sky-dark-mode font-medium text-sm">
                    {user.display_name.charAt(0).toUpperCase() || 'U'}
                  </span>
                </div>
                <span className="hidden sm:block text-sm font-medium text-ink dark:text-ink-dark">
                  {user.display_name}
                </span>
                <svg
                  className="w-4 h-4 text-ink-muted"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M19 9l-7 7-7-7"
                  />
                </svg>
              </button>

              {userMenuOpen && (
                <>
                  <div
                    className="fixed inset-0 z-40"
                    onClick={() => setUserMenuOpen(false)}
                    aria-hidden="true"
                  />
                  <div className="absolute right-0 mt-2 w-48 bg-paper dark:bg-paper-dark rounded-lg shadow-lg border border-border dark:border-border-dark py-1 z-50">
                    <button
                      type="button"
                      onClick={() => {
                        setUserMenuOpen(false);
                        logout.mutate();
                      }}
                      disabled={logout.isPending}
                      className="w-full flex items-center gap-2 px-4 py-2 text-sm text-coral dark:text-coral-dark-mode hover:bg-paper-muted/50 dark:hover:bg-paper-dark/50 disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      <svg
                        className="w-4 h-4"
                        fill="none"
                        stroke="currentColor"
                        viewBox="0 0 24 24"
                        aria-hidden="true"
                      >
                        <path
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          strokeWidth={2}
                          d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1"
                        />
                      </svg>
                      {logout.isPending ? 'Cerrando sesión...' : 'Cerrar sesión'}
                    </button>
                  </div>
                </>
              )}
            </div>
          </div>
        </header>

        {/* Main content area */}
        <main className="flex-1 p-4 lg:p-6 overflow-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
