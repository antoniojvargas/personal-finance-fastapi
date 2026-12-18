import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router';
import { api } from '../api/client';
import { queryClient } from '../api/queryClient';

type VerifyStatus = 'loading' | 'success' | 'error';

/**
 * Auth Verify Page - Handles magic link verification.
 * Reads token from URL query params and calls /api/auth/verify.
 */
export default function AuthVerifyPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [status, setStatus] = useState<VerifyStatus>('loading');
  const [errorMessage, setErrorMessage] = useState('');

  useEffect(() => {
    async function verifyToken() {
      const token = searchParams.get('token');

      if (!token) {
        setStatus('error');
        setErrorMessage('Token de verificación no encontrado en la URL');
        return;
      }

      try {
        await api.post('/api/auth/verify', { token });
        // Invalidate auth queries to refetch user
        queryClient.invalidateQueries({ queryKey: ['finance', 'auth'] });
        setStatus('success');
        // Redirect to dashboard after short delay
        setTimeout(() => navigate('/'), 1500);
      } catch (err) {
        setStatus('error');
        if (err && typeof err === 'object' && 'message' in err) {
          setErrorMessage((err as { message: string }).message);
        } else {
          setErrorMessage('Error al verificar el enlace. Solicita uno nuevo.');
        }
      }
    }

    verifyToken();
  }, [searchParams, navigate]);

  if (status === 'loading') {
    return (
      <div className="min-h-screen flex items-center justify-center p-4 bg-paper dark:bg-paper-dark">
        <div className="text-center max-w-md">
          <div className="w-16 h-16 mx-auto mb-6 relative">
            <svg className="w-full h-full text-sky animate-spin" fill="none" viewBox="0 0 24 24">
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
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

  if (status === 'success') {
    return (
      <div className="min-h-screen flex items-center justify-center p-4 bg-paper dark:bg-paper-dark">
        <div className="text-center max-w-md">
          <div className="w-16 h-16 mx-auto mb-6 bg-mint-light dark:bg-mint-dark/20 rounded-full flex items-center justify-center">
            <svg className="w-8 h-8 text-mint dark:text-mint-dark-mode" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
            </svg>
          </div>
          <h1 className="text-xl font-semibold text-ink dark:text-ink-dark mb-2">
            ¡Acceso concedido!
          </h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Redirigiendo al panel de control...
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-paper dark:bg-paper-dark">
      <div className="text-center max-w-md">
        <div className="w-16 h-16 mx-auto mb-6 bg-coral-light dark:bg-coral-dark/20 rounded-full flex items-center justify-center">
          <svg className="w-8 h-8 text-coral dark:text-coral-dark-mode" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
          </svg>
        </div>
        <h1 className="text-xl font-semibold text-ink dark:text-ink-dark mb-2">
          Enlace inválido o expirado
        </h1>
        <p className="text-ink-muted dark:text-ink-muted-dark mb-6">
          {errorMessage}
        </p>
        <a
          href="/login"
          className="inline-flex items-center justify-center gap-2 bg-sky text-white px-6 py-3 rounded-lg font-medium hover:bg-sky-dark focus:outline-none focus:ring-2 focus:ring-sky focus:ring-offset-2 dark:focus:ring-offset-paper-dark transition-colors"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 19l-7-7m0 0l7-7m-7 7h18" />
          </svg>
          Solicitar nuevo enlace
        </a>
      </div>
    </div>
  );
}