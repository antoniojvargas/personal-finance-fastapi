import { useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { api } from '../api/client';
import { queryClient } from '../api/queryClient';

interface LoginForm {
  email: string;
}

interface LoginError {
  message: string;
  code?: string;
}

/**
 * Login Page - Magic link authentication.
 * Users enter their email to receive a magic link.
 */
export default function LoginPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<LoginError | null>(null);
  const [success, setSuccess] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setIsLoading(true);

    try {
      await api.post('/api/auth/magic-link', { email });
      setSuccess(true);
      setEmail('');
    } catch (err) {
      if (err && typeof err === 'object' && 'message' in err) {
        setError(err as LoginError);
      } else {
        setError({ message: 'Error al enviar el enlace mágico' });
      }
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-paper dark:bg-paper-dark">
      <div className="w-full max-w-md">
        {/* Logo */}
        <div className="text-center mb-8">
          <span className="text-4xl" aria-hidden="true">💰</span>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark mt-2">
            Personal Finance
          </h1>
          <p className="text-ink-muted dark:text-ink-muted-dark mt-1">
            Inicia sesión con tu correo electrónico
          </p>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="space-y-6" noValidate>
          {success ? (
            <div className="bg-mint-light dark:bg-mint-dark/20 border border-mint dark:border-mint-dark-mode rounded-lg p-4 text-center">
              <svg className="w-8 h-8 mx-auto text-mint dark:text-mint-dark-mode" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
              </svg>
              <p className="text-mint dark:text-mint-dark-mode mt-2 font-medium">
                ¡Enlace enviado!
              </p>
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark mt-1">
                Revisa tu bandeja de entrada en <strong>{email}</strong> y haz clic en el enlace para acceder.
              </p>
            </div>
          ) : (
            <>
              {error && (
                <div className="bg-coral-light dark:bg-coral-dark/20 border border-coral dark:border-coral-dark-mode rounded-lg p-4" role="alert">
                  <p className="text-coral dark:text-coral-dark-mode text-sm">{error.message}</p>
                </div>
              )}

              <div>
                <label htmlFor="email" className="block text-sm font-medium text-ink dark:text-ink-dark mb-1">
                  Correo electrónico
                </label>
                <input
                  type="email"
                  id="email"
                  name="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  disabled={isLoading || success}
                  className="w-full px-4 py-3 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark placeholder-ink-muted dark:placeholder-ink-muted-dark focus:outline-none focus:ring-2 focus:ring-sky focus:border-transparent disabled:opacity-50 disabled:cursor-not-allowed"
                  placeholder="tu@email.com"
                  aria-describedby={error ? 'email-error' : undefined}
                />
                {error && (
                  <p id="email-error" className="mt-1 text-sm text-coral dark:text-coral-dark-mode" role="alert">
                    {error.message}
                  </p>
                )}
              </div>

              <button
                type="submit"
                disabled={isLoading || success}
                className="w-full bg-sky text-white py-3 px-4 rounded-lg font-medium hover:bg-sky-dark focus:outline-none focus:ring-2 focus:ring-sky focus:ring-offset-2 dark:focus:ring-offset-paper-dark disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
              >
                {isLoading ? (
                  <span className="flex items-center justify-center gap-2">
                    <svg className="animate-spin h-5 w-5" viewBox="0 0 24 24">
                      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
                      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
                    </svg>
                    Enviando...
                  </span>
                ) : (
                  'Enviar enlace mágico'
                )}
              </button>
            </>
          )}
        </form>

        {/* Footer */}
        <p className="mt-6 text-center text-sm text-ink-muted dark:text-ink-muted-dark">
          ¿No tienes cuenta?{' '}
          <Link to="/register" className="text-sky hover:underline font-medium">
            Regístrate
          </Link>
        </p>
      </div>
    </div>
  );
}