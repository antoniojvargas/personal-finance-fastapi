import { createBrowserRouter, lazy, redirect } from 'react-router';
import { queryClient } from './api/queryClient';

/**
 * Root layout - provides providers and outlet for nested routes.
 * This is the main app shell that wraps everything.
 */
export const RootLayout = lazy(() => import('./layouts/RootLayout'));

/**
 * Protected layout - requires authentication, provides sidebar/navigation.
 * Wraps all authenticated routes.
 */
export const ProtectedLayout = lazy(() => import('./layouts/ProtectedLayout'));

/**
 * Login page - public route for authentication.
 */
export const LoginPage = lazy(() => import('./pages/LoginPage'));

/**
 * Auth verify page - handles magic link verification.
 */
export const AuthVerifyPage = lazy(() => import('./pages/AuthVerifyPage'));

/**
 * Dashboard - home page after login.
 */
export const DashboardPage = lazy(() => import('./pages/DashboardPage'));

/**
 * Transactions page - heavy page with tables, filters, pagination.
 */
export const TransactionsPage = lazy(() => import('./pages/TransactionsPage'));

/**
 * Accounts page - manage financial accounts.
 */
export const AccountsPage = lazy(() => import('./pages/AccountsPage'));

/**
 * Budgets page - budget tracking and management.
 */
export const BudgetsPage = lazy(() => import('./pages/BudgetsPage'));

/**
 * Imports page - CSV import functionality.
 */
export const ImportsPage = lazy(() => import('./pages/ImportsPage'));

/**
 * Reports page - financial reports and analytics.
 */
export const ReportsPage = lazy(() => import('./pages/ReportsPage'));

/**
 * Loader to check authentication status.
 * Returns user data if authenticated, null otherwise.
 */
async function checkAuth() {
  try {
    const response = await fetch('/api/auth/me', {
      credentials: 'include',
    });
    if (response.ok) {
      return response.json();
    }
    return null;
  } catch {
    return null;
  }
}

/**
 * Protected route loader - redirects to /login if not authenticated.
 */
async function requireAuth() {
  const user = await checkAuth();
  if (!user) {
    throw redirect('/login');
  }
  return user;
}

/**
 * Public route loader - redirects to / if already authenticated.
 */
async function redirectIfAuthenticated() {
  const user = await checkAuth();
  if (user) {
    throw redirect('/');
  }
  return null;
}

/**
 * React Router 7 Data Mode Router Configuration.
 * Uses loaders for data fetching and lazy() for code splitting.
 */
export const router = createBrowserRouter([
  {
    // Root layout wraps everything
    Component: RootLayout,
    children: [
      {
        // Public routes - no authentication required
        children: [
          {
            path: '/login',
            Component: LoginPage,
            loader: redirectIfAuthenticated,
          },
          {
            path: '/auth/verify',
            Component: AuthVerifyPage,
            loader: redirectIfAuthenticated,
          },
        ],
      },
      {
        // Protected routes - require authentication
        Component: ProtectedLayout,
        loader: requireAuth,
        children: [
          {
            index: true,
            Component: DashboardPage,
          },
          {
            path: 'transactions',
            Component: TransactionsPage,
          },
          {
            path: 'accounts',
            Component: AccountsPage,
          },
          {
            path: 'budgets',
            Component: BudgetsPage,
          },
          {
            path: 'imports',
            Component: ImportsPage,
          },
          {
            path: 'reports',
            Component: ReportsPage,
          },
        ],
      },
    ],
  },
]);