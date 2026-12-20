import { useEffect, useId, useRef, type ReactNode } from 'react';
import { cn } from '../../lib/cn';

export interface DialogProps {
  open: boolean;
  onClose: () => void;
  title?: string;
  description?: string;
  ariaLabel?: string;
  children: ReactNode;
  footer?: ReactNode;
  closeOnBackdropClick?: boolean;
  closeOnEscape?: boolean;
  showCloseButton?: boolean;
  className?: string;
}

const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(', ');

function getFocusableElements(container: HTMLElement): HTMLElement[] {
  return Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
    element =>
      !element.hidden &&
      element.getAttribute('aria-hidden') !== 'true' &&
      element.closest('[hidden]') === null
  );
}

function openDialog(dialog: HTMLDialogElement): void {
  if (dialog.open) return;
  if (typeof dialog.showModal === 'function') {
    try {
      dialog.showModal();
      return;
    } catch {
      // Fall back to the open attribute when showModal is unavailable.
    }
  }
  dialog.setAttribute('open', '');
}

function closeDialog(dialog: HTMLDialogElement): void {
  if (!dialog.open) return;
  if (typeof dialog.close === 'function') {
    try {
      dialog.close();
      return;
    } catch {
      // Fall through to removing the attribute.
    }
  }
  dialog.removeAttribute('open');
}

/**
 * Modal dialog built on the native <dialog> element.
 * Traps Tab focus inside the dialog and returns focus to the previously
 * focused element when closed or unmounted.
 */
export function Dialog({
  open,
  onClose,
  title,
  description,
  ariaLabel = 'Diálogo',
  children,
  footer,
  closeOnBackdropClick = true,
  closeOnEscape = true,
  showCloseButton = true,
  className,
}: DialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const descriptionId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return undefined;

    if (!open) {
      closeDialog(dialog);
      return undefined;
    }

    const previousActiveElement =
      document.activeElement instanceof HTMLElement && document.activeElement !== document.body
        ? document.activeElement
        : null;

    openDialog(dialog);

    const focusableElements = getFocusableElements(dialog);
    const initialFocusTarget = focusableElements[0] ?? dialog;
    initialFocusTarget.focus();

    return () => {
      closeDialog(dialog);
      if (previousActiveElement?.isConnected) {
        previousActiveElement.focus();
      }
    };
  }, [open]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog || !open) return undefined;
    const dialogElement = dialog;

    function handleCancel(event: Event) {
      event.preventDefault();
      if (closeOnEscape) onClose();
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        if (closeOnEscape) {
          event.preventDefault();
          onClose();
        }
        return;
      }

      if (event.key !== 'Tab') return;

      const focusableElements = getFocusableElements(dialogElement);
      if (focusableElements.length === 0) {
        event.preventDefault();
        dialogElement.focus();
        return;
      }

      const first = focusableElements[0];
      const last = focusableElements[focusableElements.length - 1];
      const active = document.activeElement;
      const focusIsInside =
        active instanceof HTMLElement && active !== dialogElement && dialogElement.contains(active);

      if (event.shiftKey) {
        if (!focusIsInside || active === first) {
          event.preventDefault();
          last.focus();
        }
      } else if (!focusIsInside || active === last) {
        event.preventDefault();
        first.focus();
      }
    }

    function handleBackdropClick(event: MouseEvent) {
      if (closeOnBackdropClick && event.target === dialog) {
        onClose();
      }
    }

    dialog.addEventListener('cancel', handleCancel);
    dialog.addEventListener('keydown', handleKeyDown);
    dialog.addEventListener('click', handleBackdropClick);

    return () => {
      dialog.removeEventListener('cancel', handleCancel);
      dialog.removeEventListener('keydown', handleKeyDown);
      dialog.removeEventListener('click', handleBackdropClick);
    };
  }, [open, onClose, closeOnEscape, closeOnBackdropClick]);

  const hasHeader = Boolean(title || description || showCloseButton);

  return (
    <dialog
      ref={dialogRef}
      tabIndex={-1}
      aria-labelledby={title ? titleId : undefined}
      aria-label={title ? undefined : ariaLabel}
      aria-describedby={description ? descriptionId : undefined}
      className={cn(
        'm-auto w-[calc(100%-2rem)] max-w-lg overflow-y-auto rounded-xl border border-border bg-paper p-0 text-ink shadow-xl backdrop:bg-black/50 dark:border-border-dark dark:bg-paper-dark dark:text-ink-dark',
        className
      )}
    >
      {hasHeader && (
        <div className="flex items-start justify-between gap-4 border-b border-border px-6 py-4 dark:border-border-dark">
          <div className="min-w-0">
            {title && (
              <h2 id={titleId} className="text-lg font-semibold text-ink dark:text-ink-dark">
                {title}
              </h2>
            )}
            {description && (
              <p
                id={descriptionId}
                className="mt-1 text-sm text-ink-muted dark:text-ink-muted-dark"
              >
                {description}
              </p>
            )}
          </div>
          {showCloseButton && (
            <button
              type="button"
              onClick={onClose}
              aria-label="Cerrar diálogo"
              className="-mr-2 rounded-lg p-2 text-ink-muted transition-colors hover:bg-paper-muted hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky dark:text-ink-muted-dark dark:hover:bg-paper-muted-dark dark:hover:text-ink-dark"
            >
              <svg
                className="h-5 w-5"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                aria-hidden="true"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M6 18L18 6M6 6l12 12"
                />
              </svg>
            </button>
          )}
        </div>
      )}
      <div className="px-6 py-4">{children}</div>
      {footer && (
        <div className="flex flex-wrap justify-end gap-3 border-t border-border px-6 py-4 dark:border-border-dark">
          {footer}
        </div>
      )}
    </dialog>
  );
}
