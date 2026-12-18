import { useEffect, useState } from 'react';
import { Link } from 'react-router';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { api, getErrorMessage, isApiError } from '../api/client';

const RESEND_COOLDOWN_SECONDS = 60;

const loginSchema = z.object({
  email: z
    .string()
    .trim()
    .min(1, 'El correo electrónico es obligatorio')
    .pipe(z.email('Introduce un correo electrónico válido')),
});

type LoginFormValues = z.infer<typeof loginSchema>;

type ResendFeedback = { type: 'success' | 'error'; message: string };

/**
 * Login Page - Magic link authentication.
 * Users enter their email to receive a magic link, then see a confirmation
 * screen with a resend option available after a 60 second cooldown.
 */
export default function LoginPage() {
  const [submittedEmail, setSubmittedEmail] = useState<string | null>(null);
  const [secondsLeft, setSecondsLeft] = useState(0);
  const [isResending, setIsResending] = useState(false);
  const [resendFeedback, setResendFeedback] = useState<ResendFeedback | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
    reset,
    setError,
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: '' },
  });

  const isCountingDown = secondsLeft > 0;

  useEffect(() => {
    if (!isCountingDown) return undefined;
    const intervalId = window.setInterval(() => {
      setSecondsLeft(current => Math.max(0, current - 1));
    }, 1000);
    return () => window.clearInterval(intervalId);
  }, [isCountingDown]);

  async function onSubmit(values: LoginFormValues) {
    try {
      await api.post('/api/auth/magic-link', { email: values.email });
      setSubmittedEmail(values.email);
      setResendFeedback(null);
      setSecondsLeft(RESEND_COOLDOWN_SECONDS);
    } catch (err) {
      setError('root', {
        message: isApiError(err)
          ? getErrorMessage(err)
          : 'No pudimos enviar el enlace. Inténtalo de nuevo.',
      });
    }
  }

  async function handleResend() {
    if (!submittedEmail || isCountingDown || isResending) return;
    setIsResending(true);
    setResendFeedback(null);

    try {
      await api.post('/api/auth/magic-link', { email: submittedEmail });
      setSecondsLeft(RESEND_COOLDOWN_SECONDS);
      setResendFeedback({ type: 'success', message: 'Te hemos enviado un nuevo enlace.' });
    } catch (err) {
      setResendFeedback({
        type: 'error',
        message: isApiError(err)
          ? getErrorMessage(err)
          : 'No pudimos reenviar el enlace. Inténtalo de nuevo.',
      });
    } finally {
      setIsResending(false);
    }
  }

  function handleChangeEmail() {
    setSubmittedEmail(null);
    setResendFeedback(null);
    setSecondsLeft(0);
    reset({ email: submittedEmail ?? '' });
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-paper dark:bg-paper-dark">
      <div className="w-full max-w-md">
        {/* Logo */}
        <div className="text-center mb-8">
          <span className="text-4xl" aria-hidden="true">
            💰
          </span>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark mt-2">
            Personal Finance
          </h1>
          <p className="text-ink-muted dark:text-ink-muted-dark mt-1">
            {submittedEmail
              ? 'Te enviamos un enlace de acceso'
              : 'Inicia sesión con tu correo electrónico'}
          </p>
        </div>

        {submittedEmail ? (
          <div className="bg-paper dark:bg-paper-dark border border-border dark:border-border-dark rounded-lg p-6 text-center">
            <div className="w-12 h-12 mx-auto mb-4 bg-mint-light dark:bg-mint-dark/20 rounded-full flex items-center justify-center">
              <svg
                className="w-6 h-6 text-mint dark:text-mint-dark-mode"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
                aria-hidden="true"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"
                />
              </svg>
            </div>

            <h2 className="text-xl font-semibold text-ink dark:text-ink-dark">Revisa tu correo</h2>
            <p className="mt-2 text-sm text-ink-muted dark:text-ink-muted-dark">
              Hemos enviado un enlace de acceso a{' '}
              <strong className="text-ink dark:text-ink-dark">{submittedEmail}</strong>. Haz clic en
              él para iniciar sesión.
            </p>

            {resendFeedback && (
              <p
                className={`mt-4 text-sm ${
                  resendFeedback.type === 'success'
                    ? 'text-mint dark:text-mint-dark-mode'
                    : 'text-coral dark:text-coral-dark-mode'
                }`}
                role={resendFeedback.type === 'error' ? 'alert' : 'status'}
              >
                {resendFeedback.message}
              </p>
            )}

            <button
              type="button"
              onClick={handleResend}
              disabled={isCountingDown || isResending}
              className="mt-6 w-full bg-sky text-white py-3 px-4 rounded-lg font-medium hover:bg-sky-dark focus:outline-none focus:ring-2 focus:ring-sky focus:ring-offset-2 dark:focus:ring-offset-paper-dark disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            >
              {isResending
                ? 'Reenviando...'
                : isCountingDown
                  ? `Reenviar enlace en ${secondsLeft} s`
                  : 'Reenviar enlace'}
            </button>
            <p className="mt-2 text-xs text-ink-muted dark:text-ink-muted-dark" aria-live="polite">
              {isCountingDown
                ? 'Podrás solicitar otro enlace cuando termine la cuenta atrás.'
                : '¿No lo encuentras? Revisa tu carpeta de spam.'}
            </p>

            <button
              type="button"
              onClick={handleChangeEmail}
              className="mt-4 text-sm text-sky hover:underline font-medium"
            >
              Usar otro correo electrónico
            </button>
          </div>
        ) : (
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-6" noValidate>
            {errors.root?.message && (
              <div
                className="bg-coral-light dark:bg-coral-dark/20 border border-coral dark:border-coral-dark-mode rounded-lg p-4"
                role="alert"
              >
                <p className="text-coral dark:text-coral-dark-mode text-sm">
                  {errors.root.message}
                </p>
              </div>
            )}

            <div>
              <label
                htmlFor="email"
                className="block text-sm font-medium text-ink dark:text-ink-dark mb-1"
              >
                Correo electrónico
              </label>
              <input
                type="email"
                id="email"
                autoComplete="email"
                placeholder="tu@email.com"
                aria-invalid={errors.email ? 'true' : 'false'}
                aria-describedby={errors.email ? 'email-error' : undefined}
                disabled={isSubmitting}
                {...register('email')}
                className="w-full px-4 py-3 rounded-lg border border-border dark:border-border-dark bg-paper dark:bg-paper-dark text-ink dark:text-ink-dark placeholder-ink-muted dark:placeholder-ink-muted-dark focus:outline-none focus:ring-2 focus:ring-sky focus:border-transparent disabled:opacity-50 disabled:cursor-not-allowed"
              />
              {errors.email?.message && (
                <p
                  id="email-error"
                  className="mt-1 text-sm text-coral dark:text-coral-dark-mode"
                  role="alert"
                >
                  {errors.email.message}
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full bg-sky text-white py-3 px-4 rounded-lg font-medium hover:bg-sky-dark focus:outline-none focus:ring-2 focus:ring-sky focus:ring-offset-2 dark:focus:ring-offset-paper-dark disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            >
              {isSubmitting ? (
                <span className="flex items-center justify-center gap-2">
                  <svg className="animate-spin h-5 w-5" viewBox="0 0 24 24" aria-hidden="true">
                    <circle
                      className="opacity-25"
                      cx="12"
                      cy="12"
                      r="10"
                      stroke="currentColor"
                      strokeWidth="4"
                      fill="none"
                    />
                    <path
                      className="opacity-75"
                      fill="currentColor"
                      d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
                    />
                  </svg>
                  Enviando...
                </span>
              ) : (
                'Enviar enlace mágico'
              )}
            </button>
          </form>
        )}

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
