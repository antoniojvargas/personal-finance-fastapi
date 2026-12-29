import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { api, getErrorMessage, isApiError } from '../../../api/client';
import { queryKeys } from '../../../api/keys';
import { queryClient } from '../../../api/queryClient';

/**
 * Module-level cache of verification requests keyed by token.
 * Magic link tokens are single-use, and React StrictMode invokes effects
 * twice on mount. Reusing the same promise guarantees the POST runs once.
 */
const verificationRequests = new Map<string, Promise<unknown>>();

function verifyMagicLinkOnce(token: string): Promise<unknown> {
  const existing = verificationRequests.get(token);
  if (existing) {
    return existing;
  }
  const pending = api.post('/api/auth/verify', { token });
  verificationRequests.set(token, pending);
  return pending;
}

/**
 * Removes the token query param from the visible URL and history entry
 * while keeping React Router's history state intact.
 */
function stripTokenFromUrl(): void {
  const url = new URL(window.location.href);
  if (!url.searchParams.has('token')) {
    return;
  }
  url.searchParams.delete('token');
  window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`);
}

/**
 * Auth Verify Page - Handles magic link verification.
 * Reads the token from the URL, submits it once, cleans the URL and
 * redirects to the dashboard on success. Shows an accessible error when
 * the link is missing, expired or already used.
 */
export default function AuthVerifyPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const token = searchParams.get('token');
  const [verificationError, setVerificationError] = useState<{
    token: string;
    message: string;
  } | null>(null);

  useEffect(() => {
    let active = true;

    stripTokenFromUrl();

    if (!token) {
      return undefined;
    }

    verifyMagicLinkOnce(token)
      .then(() => {
        if (!active) return;
        queryClient.invalidateQueries({ queryKey: queryKeys.auth.root() });
        navigate('/', { replace: true });
      })
      .catch((error: unknown) => {
        if (!active) return;
        let message = 'No pudimos verificar el enlace. Inténtalo de nuevo.';
        if (isApiError(error) && error.status === 401) {
          message = 'Este enlace ha caducado o ya fue utilizado. Solicita uno nuevo para acceder.';
        } else if (isApiError(error)) {
          message = getErrorMessage(error);
        }
        setVerificationError({ token, message });
      });

    return () => {
      active = false;
    };
  }, [token, navigate]);

  const errorMessage =
    token === null
      ? 'El enlace de acceso no es válido. Solicita uno nuevo.'
      : verificationError?.token === token
        ? verificationError.message
        : null;

  if (errorMessage === null) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4 bg-paper dark:bg-paper-dark">
        <div className="text-center max-w-md" role="status" aria-live="polite">
          <div className="w-16 h-16 mx-auto mb-6 relative">
            <svg
              className="w-full h-full text-sky animate-spin"
              fill="none"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <circle
                className="opacity-25"
                cx="12"
                cy="12"
                r="10"
                stroke="currentColor"
                strokeWidth="4"
              />
              <path
                className="opacity-75"
                fill="currentColor"
                d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
              />
            </svg>
          </div>
          <h1 className="text-xl font-semibold text-ink dark:text-ink-dark mb-2">
            Verificando tu acceso
          </h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Por favor espera mientras validamos tu enlace mágico...
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-paper dark:bg-paper-dark">
      <div className="text-center max-w-md" role="alert">
        <div className="w-16 h-16 mx-auto mb-6 bg-coral-light dark:bg-coral-dark/20 rounded-full flex items-center justify-center">
          <svg
            className="w-8 h-8 text-coral dark:text-coral-dark-mode"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
            aria-hidden="true"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M6 18L18 6M6 6l12 12"
            />
          </svg>
        </div>
        <h1 className="text-xl font-semibold text-ink dark:text-ink-dark mb-2">
          Enlace inválido o caducado
        </h1>
        <p className="text-ink-muted dark:text-ink-muted-dark mb-6">{errorMessage}</p>
        <Link
          to="/login"
          className="inline-flex items-center justify-center gap-2 bg-sky text-white px-6 py-3 rounded-lg font-medium hover:bg-sky-dark focus:outline-none focus:ring-2 focus:ring-sky focus:ring-offset-2 dark:focus:ring-offset-paper-dark transition-colors"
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
              d="M10 19l-7-7m0 0l7-7m-7 7h18"
            />
          </svg>
          Solicitar nuevo enlace
        </Link>
      </div>
    </div>
  );
}
