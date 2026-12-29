import { lazy } from 'react';
import { createBrowserRouter, redirect } from 'react-router';
import { isApiError } from './api/client';
import { queryClient } from './api/queryClient';
import { meQueryOptions } from './features/auth/hooks/useMe';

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
export const LoginPage = lazy(() => import('./features/auth/pages/LoginPage'));

/**
 * Auth verify page - handles magic link verification.
 */
export const AuthVerifyPage = lazy(() => import('./features/auth/pages/AuthVerifyPage'));

/**
 * Dashboard - home page after login.
 */
export const DashboardPage = lazy(() => import('./features/dashboard/pages/DashboardPage'));

/**
 * Transactions page - heavy page with tables, filters, pagination.
 */
export const TransactionsPage = lazy(
  () => import('./features/transactions/pages/TransactionsPage')
);

/**
 * Accounts page - manage financial accounts.
 */
export const AccountsPage = lazy(() => import('./features/accounts/pages/AccountsPage'));

/**
 * Budgets page - budget tracking and management.
 */
export const BudgetsPage = lazy(() => import('./features/budgets/pages/BudgetsPage'));

/**
 * Imports page - CSV import functionality.
 */
export const ImportsPage = lazy(() => import('./features/imports/pages/ImportsPage'));

/**
 * Reports page - financial reports and analytics.
 */
export const ReportsPage = lazy(() => import('./features/reports/pages/ReportsPage'));

/**
 * Protected route loader - redirects to /login on 401 (unauthenticated).
 * Other failures propagate instead of silently treating the user as logged out.
 */
async function requireAuth() {
  try {
    return await queryClient.ensureQueryData(meQueryOptions);
  } catch (error) {
    if (isApiError(error) && error.status === 401) {
      throw redirect('/login');
    }
    throw error;
  }
}

/**
 * Public route loader - redirects to / if already authenticated.
 */
async function redirectIfAuthenticated() {
  try {
    await queryClient.ensureQueryData(meQueryOptions);
  } catch {
    return null;
  }
  throw redirect('/');
}

/**
 * React Router 7 Data Mode Router Configuration.
 * Uses loaders for data fetching and lazy() for code splitting.
 */
// eslint-disable-next-line react-refresh/only-export-components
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
            path: '/register',
            loader: () => redirect('/login'),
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
