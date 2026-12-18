import { act, createRef, useState, type ReactElement } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  Amount,
  Button,
  CategorySelect,
  Dialog,
  EmptyState,
  MoneyInput,
  Skeleton,
  Toast,
  type CategorySelectNode,
  type CategorySelectProps,
  type MoneyInputProps,
} from '..';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const mounted: Array<{ root: ReturnType<typeof createRoot>; container: HTMLElement }> = [];

function render(element: ReactElement): HTMLElement {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  act(() => {
    root.render(element);
  });
  mounted.push({ root, container });
  return container;
}

afterEach(() => {
  for (const { root, container } of mounted.splice(0)) {
    act(() => {
      root.unmount();
    });
    container.remove();
  }
});

function setInputValue(input: HTMLInputElement, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
  expect(setter).toBeDefined();
  act(() => {
    setter!.call(input, value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
}

function dispatchKey(target: EventTarget, key: string, options: { shiftKey?: boolean } = {}): void {
  act(() => {
    target.dispatchEvent(
      new KeyboardEvent('keydown', {
        key,
        bubbles: true,
        cancelable: true,
        shiftKey: options.shiftKey ?? false,
      })
    );
  });
}

function dispatchClick(target: EventTarget): void {
  act(() => {
    target.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
  });
}

function dispatchMouseDown(target: EventTarget): void {
  act(() => {
    target.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
  });
}

describe('Button', () => {
  it('renders a default type=button and forwards clicks and refs', () => {
    const onClick = vi.fn();
    const ref = createRef<HTMLButtonElement>();
    const container = render(
      <Button ref={ref} onClick={onClick} variant="secondary" size="lg" fullWidth>
        Guardar
      </Button>
    );
    const button = container.querySelector('button')!;

    expect(button.type).toBe('button');
    expect(button.textContent).toBe('Guardar');
    expect(button.className).toContain('w-full');
    expect(button.className).toContain('border-border');
    expect(button.className).toContain('text-base');
    expect(ref.current).toBe(button);

    act(() => button.click());
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('disables and shows a spinner while loading', () => {
    const onClick = vi.fn();
    const container = render(
      <Button isLoading onClick={onClick}>
        Enviar
      </Button>
    );
    const button = container.querySelector('button')!;

    expect(button.disabled).toBe(true);
    expect(button.getAttribute('aria-busy')).toBe('true');
    expect(container.querySelector('svg.animate-spin')).not.toBeNull();

    act(() => button.click());
    expect(onClick).not.toHaveBeenCalled();
  });

  it('supports explicit submit type and variant/size classes', () => {
    const container = render(
      <Button type="submit" variant="danger" size="sm">
        Borrar
      </Button>
    );
    const button = container.querySelector('button')!;

    expect(button.type).toBe('submit');
    expect(button.getAttribute('aria-busy')).toBeNull();
    expect(button.className).toContain('bg-coral');
    expect(button.className).toContain('px-3');
    expect(button.className).toContain('text-sm');
    expect(container.querySelector('svg')).toBeNull();
  });
});

describe('Dialog', () => {
  it('wires title, description, footer and close button', () => {
    const onClose = vi.fn();
    const container = render(
      <Dialog
        open
        onClose={onClose}
        title="Eliminar cuenta"
        description="Esta acción no se puede deshacer."
        footer={
          <button type="button" id="confirm-action">
            Confirmar
          </button>
        }
      >
        <p>Contenido del diálogo</p>
      </Dialog>
    );
    const dialog = container.querySelector('dialog')!;

    expect(dialog.hasAttribute('open')).toBe(true);

    const titleId = dialog.getAttribute('aria-labelledby');
    expect(titleId).toBeTruthy();
    expect(document.getElementById(titleId!)?.textContent).toBe('Eliminar cuenta');

    const descriptionId = dialog.getAttribute('aria-describedby');
    expect(descriptionId).toBeTruthy();
    expect(document.getElementById(descriptionId!)?.textContent).toBe(
      'Esta acción no se puede deshacer.'
    );

    expect(document.getElementById('confirm-action')?.textContent).toBe('Confirmar');
    expect(dialog.textContent).toContain('Contenido del diálogo');

    const closeButton = dialog.querySelector<HTMLButtonElement>(
      'button[aria-label="Cerrar diálogo"]'
    )!;
    expect(closeButton).not.toBeNull();
    act(() => closeButton.click());
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('falls back to an aria-label and can hide the close button', () => {
    const container = render(
      <Dialog open onClose={() => {}} showCloseButton={false}>
        <p>Solo contenido</p>
      </Dialog>
    );
    const dialog = container.querySelector('dialog')!;

    expect(dialog.getAttribute('aria-label')).toBe('Diálogo');
    expect(dialog.querySelector('button[aria-label="Cerrar diálogo"]')).toBeNull();
    expect(dialog.querySelector('h2')).toBeNull();
  });

  it('traps Tab focus and returns focus to the trigger when closed', () => {
    function Harness() {
      const [open, setOpen] = useState(false);
      return (
        <>
          <button type="button" onClick={() => setOpen(true)}>
            Abrir diálogo
          </button>
          <Dialog open={open} onClose={() => setOpen(false)} title="Editar" showCloseButton={false}>
            <button type="button" id="dialog-first">
              Primero
            </button>
            <button type="button" id="dialog-last">
              Último
            </button>
          </Dialog>
        </>
      );
    }

    const container = render(<Harness />);
    const trigger = container.querySelector('button')!;
    act(() => trigger.focus());
    expect(document.activeElement).toBe(trigger);

    act(() => trigger.click());
    const dialog = container.querySelector('dialog')!;
    expect(dialog.hasAttribute('open')).toBe(true);

    const first = document.getElementById('dialog-first')!;
    const last = document.getElementById('dialog-last')!;
    expect(document.activeElement).toBe(first);

    act(() => last.focus());
    dispatchKey(last, 'Tab');
    expect(document.activeElement).toBe(first);

    dispatchKey(first, 'Tab', { shiftKey: true });
    expect(document.activeElement).toBe(last);

    dispatchKey(last, 'Escape');
    expect(dialog.hasAttribute('open')).toBe(false);
    expect(document.activeElement).toBe(trigger);
  });

  it('closes on backdrop click and cancel, while ignoring content clicks', () => {
    const onClose = vi.fn();
    const container = render(
      <Dialog open onClose={onClose} title="Modal">
        <button type="button" id="dialog-content">
          Dentro
        </button>
      </Dialog>
    );
    const dialog = container.querySelector('dialog')!;
    const content = document.getElementById('dialog-content')!;

    dispatchClick(content);
    expect(onClose).not.toHaveBeenCalled();

    dispatchClick(dialog);
    expect(onClose).toHaveBeenCalledTimes(1);

    act(() => {
      dialog.dispatchEvent(new Event('cancel', { cancelable: true }));
    });
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it('respects closeOnBackdropClick=false and closeOnEscape=false', () => {
    const onClose = vi.fn();
    const container = render(
      <Dialog
        open
        onClose={onClose}
        title="Bloqueado"
        closeOnBackdropClick={false}
        closeOnEscape={false}
      >
        <p>Contenido</p>
      </Dialog>
    );
    const dialog = container.querySelector('dialog')!;

    dispatchClick(dialog);
    dispatchKey(dialog, 'Escape');
    act(() => {
      dialog.dispatchEvent(new Event('cancel', { cancelable: true }));
    });

    expect(onClose).not.toHaveBeenCalled();
  });
});

describe('Toast', () => {
  it('exposes role=status with title, content and icon', () => {
    const container = render(
      <Toast variant="success" title="Guardado">
        <p>Cambios guardados</p>
      </Toast>
    );
    const toast = container.querySelector('[role="status"]')!;

    expect(toast.getAttribute('aria-live')).toBe('polite');
    expect(toast.textContent).toContain('Guardado');
    expect(toast.textContent).toContain('Cambios guardados');
    expect(toast.className).toContain('border-mint');
    expect(toast.querySelector('span[aria-hidden="true"] svg')).not.toBeNull();
    expect(container.querySelector('button')).toBeNull();
  });

  it('keeps role=status for error variants and supports dismiss', () => {
    const onDismiss = vi.fn();
    const container = render(
      <Toast variant="error" title="Error" onDismiss={onDismiss} dismissLabel="Cerrar aviso">
        Falló
      </Toast>
    );
    const toast = container.querySelector('[role="status"]')!;

    expect(toast.getAttribute('role')).toBe('status');
    expect(toast.className).toContain('border-coral');

    const button = container.querySelector<HTMLButtonElement>('button[aria-label="Cerrar aviso"]')!;
    expect(button).not.toBeNull();
    act(() => button.click());
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('renders info and warning variants with distinct borders', () => {
    const container = render(
      <div>
        <Toast variant="info">Info</Toast>
        <Toast variant="warning">Aviso</Toast>
      </div>
    );
    const toasts = Array.from(container.querySelectorAll<HTMLElement>('[role="status"]'));
    expect(toasts).toHaveLength(2);
    expect(toasts[0].className).toContain('border-sky');
    expect(toasts[1].className).toContain('border-amber');
  });
});

describe('Skeleton', () => {
  it('is decorative and supports text, circular and rectangular shapes', () => {
    const container = render(
      <div>
        <Skeleton />
        <Skeleton variant="circular" className="h-12 w-12" />
        <Skeleton variant="rectangular" />
      </div>
    );
    const skeletons = Array.from(container.querySelectorAll<HTMLElement>('[aria-hidden="true"]'));

    expect(skeletons).toHaveLength(3);
    expect(skeletons[0].className).toContain('animate-pulse');
    expect(skeletons[0].className).toContain('h-4');
    expect(skeletons[1].className).toContain('rounded-full');
    expect(skeletons[1].className).toContain('h-12');
    expect(skeletons[2].className).toContain('rounded-lg');
    expect(skeletons[2].className).toContain('h-24');
  });
});

describe('EmptyState', () => {
  it('renders title, description, icon and action', () => {
    const container = render(
      <EmptyState
        title="Sin movimientos"
        description="Añade tu primer movimiento"
        icon={<span data-testid="empty-icon">📭</span>}
        action={<button type="button">Crear</button>}
        className="custom-empty"
      />
    );

    expect(container.querySelector('h3')?.textContent).toBe('Sin movimientos');
    expect(container.textContent).toContain('Añade tu primer movimiento');
    expect(container.querySelector('button')?.textContent).toBe('Crear');
    expect(container.querySelector('.custom-empty')).not.toBeNull();
    expect(
      container.querySelector('[data-testid="empty-icon"]')?.closest('[aria-hidden="true"]')
    ).not.toBeNull();
  });

  it('omits optional icon, description and action', () => {
    const container = render(<EmptyState title="Vacío" />);

    expect(container.querySelector('h3')?.textContent).toBe('Vacío');
    expect(container.querySelector('button')).toBeNull();
    expect(container.querySelector('[aria-hidden="true"]')).toBeNull();
  });
});

type MoneyInputHarnessProps = Partial<Omit<MoneyInputProps, 'valueMinor' | 'onChangeMinor'>> & {
  currency: string;
  initialValue?: number | null;
};

function renderMoneyInput({ initialValue = null, currency, ...props }: MoneyInputHarnessProps) {
  const changes: Array<number | null> = [];

  function Harness() {
    const [value, setValue] = useState<number | null>(initialValue);
    return (
      <MoneyInput
        currency={currency}
        {...props}
        valueMinor={value}
        onChangeMinor={next => {
          changes.push(next);
          setValue(next);
        }}
      />
    );
  }

  const container = render(<Harness />);
  const input = container.querySelector<HTMLInputElement>('input')!;
  return { container, input, changes };
}

describe('MoneyInput', () => {
  it('formats grouped amounts with locale separators and currency symbol', () => {
    const esContainer = render(
      <MoneyInput
        currency="EUR"
        locale="es-ES"
        valueMinor={123456}
        onChangeMinor={() => {}}
        label="Importe"
      />
    );
    const esInput = esContainer.querySelector<HTMLInputElement>('input')!;

    expect(esInput.value).toBe('1.234,56');
    expect(esInput.getAttribute('inputmode')).toBe('decimal');
    expect(esContainer.textContent).toContain('€');
    expect(esContainer.querySelector('label')?.getAttribute('for')).toBe(esInput.id);

    const usContainer = render(
      <MoneyInput currency="USD" locale="en-US" valueMinor={123456} onChangeMinor={() => {}} />
    );
    const usInput = usContainer.querySelector<HTMLInputElement>('input')!;

    expect(usInput.value).toBe('1,234.56');
    expect(usContainer.textContent).toContain('$');
  });

  it('accepts comma decimals, keeps the editing draft and preserves precision', () => {
    const { container, input, changes } = renderMoneyInput({
      currency: 'EUR',
      locale: 'es-ES',
      initialValue: 123456,
      label: 'Importe',
    });

    expect(input.value).toBe('1.234,56');
    expect(container.textContent).toContain('€');

    act(() => input.focus());
    expect(input.value).toBe('1234,56');

    setInputValue(input, '12,3');
    expect(changes.at(-1)).toBe(1230);
    expect(input.value).toBe('12,3');

    act(() => input.blur());
    expect(input.value).toBe('12,30');

    act(() => input.focus());
    setInputValue(input, '0,01');
    expect(changes.at(-1)).toBe(1);
    act(() => input.blur());
    expect(input.value).toBe('0,01');

    act(() => input.focus());
    setInputValue(input, '12,345');
    expect(changes.at(-1)).toBe(1234);
    expect(input.value).toBe('12,34');

    setInputValue(input, '1.234,56');
    expect(changes.at(-1)).toBe(123456);
    expect(input.value).toBe('1234,56');

    setInputValue(input, '-12,34');
    expect(changes.at(-1)).toBe(-1234);
    act(() => input.blur());
    expect(input.value).toBe('-12,34');

    act(() => input.focus());
    setInputValue(input, '');
    expect(changes.at(-1)).toBeNull();
    expect(input.value).toBe('');
    act(() => input.blur());
    expect(input.value).toBe('');
  });

  it('accepts dot decimals for en-US and respects grouping', () => {
    const { input, changes } = renderMoneyInput({
      currency: 'USD',
      locale: 'en-US',
      initialValue: 123456,
    });

    expect(input.value).toBe('1,234.56');
    act(() => input.focus());
    expect(input.value).toBe('1234.56');

    setInputValue(input, '12.34');
    expect(changes.at(-1)).toBe(1234);

    setInputValue(input, '12.345');
    expect(changes.at(-1)).toBe(1234);
    expect(input.value).toBe('12.34');

    setInputValue(input, '1,234.56');
    expect(changes.at(-1)).toBe(123456);
    expect(input.value).toBe('1234.56');
  });

  it('supports currencies with zero and three decimals', () => {
    const jpy = renderMoneyInput({
      currency: 'JPY',
      locale: 'es-ES',
      initialValue: 1000,
    });

    expect(jpy.input.value).toBe('1.000');
    act(() => jpy.input.focus());
    expect(jpy.input.value).toBe('1000');
    setInputValue(jpy.input, '1000,5');
    expect(jpy.changes.at(-1)).toBe(1000);
    expect(jpy.input.value).toBe('1000');

    const kwd = renderMoneyInput({
      currency: 'KWD',
      locale: 'es-ES',
      initialValue: 1234567,
    });

    expect(kwd.input.value).toBe('1.234,567');
    act(() => kwd.input.focus());
    expect(kwd.input.value).toBe('1234,567');
    setInputValue(kwd.input, '1234,5678');
    expect(kwd.changes.at(-1)).toBe(1234567);
    expect(kwd.input.value).toBe('1234,567');
  });

  it('can disallow negative values and wires hint and error accessibility', () => {
    const { container, input, changes } = renderMoneyInput({
      currency: 'EUR',
      initialValue: 1000,
      allowNegative: false,
      label: 'Límite',
      hint: 'Solo positivo',
    });

    expect(container.textContent).toContain('Solo positivo');
    expect(input.getAttribute('aria-describedby')).toContain('-hint');
    expect(input.getAttribute('aria-invalid')).toBeNull();

    act(() => input.focus());
    setInputValue(input, '-12,34');
    expect(changes.at(-1)).toBe(1234);
    expect(input.value).toBe('12,34');

    const errorContainer = render(
      <MoneyInput
        id="amount"
        currency="EUR"
        valueMinor={null}
        onChangeMinor={() => {}}
        label="Importe"
        hint="Ayuda"
        error="Campo obligatorio"
      />
    );
    const errorInput = errorContainer.querySelector<HTMLInputElement>('input')!;

    expect(errorInput.getAttribute('aria-invalid')).toBe('true');
    expect(errorInput.getAttribute('aria-describedby')).toBe('amount-error');
    const error = document.getElementById('amount-error')!;
    expect(error.getAttribute('role')).toBe('alert');
    expect(error.textContent).toBe('Campo obligatorio');
    expect(errorContainer.textContent).not.toContain('Ayuda');
  });

  it('forwards ref to the underlying input', () => {
    const ref = createRef<HTMLInputElement>();
    const container = render(
      <MoneyInput ref={ref} currency="EUR" valueMinor={null} onChangeMinor={() => {}} />
    );

    expect(ref.current).toBe(container.querySelector('input'));
  });
});

describe('Amount', () => {
  it('renders positive amounts with sign, mint color and up icon', () => {
    const container = render(<Amount amountMinor={12345} currency="EUR" locale="es-ES" />);
    const root = container.querySelector('span')!;

    expect(root.getAttribute('data-direction')).toBe('positive');
    expect(root.className).toContain('text-mint');
    expect(root.textContent).toContain('+');
    expect(root.textContent).toContain('123,45');
    expect(root.querySelector('svg')?.getAttribute('aria-hidden')).toBe('true');
    expect(root.querySelector('path')?.getAttribute('d')).toContain('M12 19V5');
  });

  it('renders negative amounts with minus sign, coral color and down icon', () => {
    const container = render(<Amount amountMinor={-12345} currency="EUR" locale="es-ES" />);
    const root = container.querySelector('span')!;

    expect(root.getAttribute('data-direction')).toBe('negative');
    expect(root.className).toContain('text-coral');
    expect(root.textContent).toContain('-');
    expect(root.textContent).toContain('123,45');
    expect(root.querySelector('path')?.getAttribute('d')).toContain('M12 5v14');
  });

  it('renders zero neutrally and supports other locales and custom classes', () => {
    const zeroContainer = render(<Amount amountMinor={0} currency="EUR" locale="es-ES" />);
    const zeroRoot = zeroContainer.querySelector('span')!;

    expect(zeroRoot.getAttribute('data-direction')).toBe('zero');
    expect(zeroRoot.className).toContain('text-ink-muted');
    expect(zeroRoot.textContent).not.toContain('+');
    expect(zeroRoot.textContent).not.toContain('-');
    expect(zeroRoot.textContent).toContain('0,00');
    expect(zeroRoot.querySelector('path')?.getAttribute('d')).toBe('M5 12h14');

    const usdContainer = render(
      <Amount amountMinor={1234} currency="USD" locale="en-US" className="extra-amount" />
    );
    const usdRoot = usdContainer.querySelector('span')!;

    expect(usdRoot.textContent).toBe('+$12.34');
    expect(usdRoot.className).toContain('extra-amount');
  });
});

const categories: CategorySelectNode[] = [
  {
    id: 'food',
    name: 'Comida',
    children: [
      { id: 'rest', name: 'Restaurantes' },
      { id: 'cafe', name: 'Cafeterías' },
    ],
  },
  {
    id: 'transport',
    name: 'Transporte',
    children: [{ id: 'fuel', name: 'Gasolina' }],
  },
  { id: 'leisure', name: 'Ocio' },
];

type CategoryHarnessProps = Partial<
  Omit<CategorySelectProps, 'categories' | 'value' | 'onChange'>
> & {
  initialValue?: string | null;
  categoriesOverride?: CategorySelectNode[];
};

function renderCategorySelect({
  initialValue = null,
  categoriesOverride = categories,
  ...props
}: CategoryHarnessProps = {}) {
  const changes: Array<string | null> = [];

  function Harness() {
    const [value, setValue] = useState<string | null>(initialValue);
    return (
      <CategorySelect
        label="Categoría"
        categories={categoriesOverride}
        {...props}
        value={value}
        onChange={next => {
          changes.push(next);
          setValue(next);
        }}
      />
    );
  }

  const container = render(<Harness />);
  const input = container.querySelector<HTMLInputElement>('[role="combobox"]')!;
  return { container, input, changes };
}

describe('CategorySelect', () => {
  it('is an accessible combobox with a labelled listbox and visible hierarchy', () => {
    const { container, input } = renderCategorySelect();

    expect(input.getAttribute('role')).toBe('combobox');
    expect(input.getAttribute('aria-expanded')).toBe('false');
    expect(input.getAttribute('aria-autocomplete')).toBe('list');
    expect(input.getAttribute('aria-haspopup')).toBe('listbox');
    expect(input.getAttribute('aria-controls')).toBeTruthy();
    expect(input.getAttribute('aria-activedescendant')).toBeNull();
    expect(container.querySelector('label')?.getAttribute('for')).toBe(input.id);

    act(() => input.focus());
    expect(input.getAttribute('aria-expanded')).toBe('true');

    const listbox = document.getElementById(input.getAttribute('aria-controls')!)!;
    expect(listbox.getAttribute('role')).toBe('listbox');
    expect(listbox.getAttribute('aria-labelledby')).toBe(container.querySelector('label')?.id);

    const options = Array.from(listbox.querySelectorAll<HTMLElement>('[role="option"]'));
    expect(options).toHaveLength(6);
    expect(options[0].textContent).toBe('Comida');
    expect(options[1].textContent).toContain('Restaurantes');
    expect(options[1].textContent).toContain('Comida /');
    expect(options[1].querySelector<HTMLElement>('span')?.style.paddingLeft).toBe('18px');
    expect(options[0].getAttribute('aria-selected')).toBe('false');
    expect(options[0].id).toBe(input.getAttribute('aria-activedescendant'));
  });

  it('shows the selected category path when closed and marks the option selected', () => {
    const { container, input } = renderCategorySelect({ initialValue: 'rest' });

    expect(input.value).toBe('Comida / Restaurantes');

    act(() => input.focus());
    expect(input.value).toBe('');

    const options = Array.from(container.querySelectorAll<HTMLElement>('[role="option"]'));
    expect(options[1].getAttribute('aria-selected')).toBe('true');
    expect(options[1].querySelector('svg')).not.toBeNull();
    expect(options[0].getAttribute('aria-selected')).toBe('false');
    expect(input.getAttribute('aria-activedescendant')).toBe(options[1].id);
  });

  it('filters accent-insensitively while keeping hierarchy context', () => {
    const { container, input } = renderCategorySelect();
    act(() => input.focus());

    setInputValue(input, 'cafeterias');
    let options = Array.from(container.querySelectorAll<HTMLElement>('[role="option"]'));
    expect(options).toHaveLength(2);
    expect(options[0].textContent).toBe('Comida');
    expect(options[1].textContent).toContain('Cafeterías');

    setInputValue(input, 'comida');
    options = Array.from(container.querySelectorAll<HTMLElement>('[role="option"]'));
    expect(options).toHaveLength(3);
    expect(options[0].textContent).toBe('Comida');
    expect(options[1].textContent).toContain('Restaurantes');
    expect(options[2].textContent).toContain('Cafeterías');

    setInputValue(input, 'gas');
    options = Array.from(container.querySelectorAll<HTMLElement>('[role="option"]'));
    expect(options).toHaveLength(2);
    expect(options[0].textContent).toBe('Transporte');
    expect(options[1].textContent).toContain('Gasolina');

    setInputValue(input, 'zzz');
    expect(container.querySelectorAll('[role="option"]')).toHaveLength(0);
    expect(container.textContent).toContain('Sin resultados');
  });

  it('supports full keyboard navigation and selection', () => {
    const { container, input, changes } = renderCategorySelect();
    const options = () => Array.from(container.querySelectorAll<HTMLElement>('[role="option"]'));

    dispatchKey(input, 'ArrowDown');
    expect(input.getAttribute('aria-expanded')).toBe('true');
    expect(input.getAttribute('aria-activedescendant')).toBe(options()[0].id);

    dispatchKey(input, 'ArrowDown');
    expect(input.getAttribute('aria-activedescendant')).toBe(options()[1].id);

    dispatchKey(input, 'ArrowUp');
    expect(input.getAttribute('aria-activedescendant')).toBe(options()[0].id);

    dispatchKey(input, 'ArrowUp');
    expect(input.getAttribute('aria-activedescendant')).toBe(options().at(-1)!.id);

    dispatchKey(input, 'ArrowDown');
    expect(input.getAttribute('aria-activedescendant')).toBe(options()[0].id);

    dispatchKey(input, 'End');
    expect(input.getAttribute('aria-activedescendant')).toBe(options().at(-1)!.id);

    dispatchKey(input, 'Home');
    expect(input.getAttribute('aria-activedescendant')).toBe(options()[0].id);

    dispatchKey(input, 'PageDown');
    expect(input.getAttribute('aria-activedescendant')).toBe(options().at(-1)!.id);

    dispatchKey(input, 'PageUp');
    expect(input.getAttribute('aria-activedescendant')).toBe(options()[0].id);

    dispatchKey(input, 'Tab');
    expect(input.getAttribute('aria-expanded')).toBe('false');

    dispatchKey(input, 'ArrowUp');
    expect(input.getAttribute('aria-expanded')).toBe('true');
    expect(input.getAttribute('aria-activedescendant')).toBe(options().at(-1)!.id);

    dispatchKey(input, 'Home');
    dispatchKey(input, 'ArrowDown');
    dispatchKey(input, 'Enter');

    expect(changes.at(-1)).toBe('rest');
    expect(input.value).toBe('Comida / Restaurantes');
    expect(input.getAttribute('aria-expanded')).toBe('false');

    const enterEvent = new KeyboardEvent('keydown', {
      key: 'Enter',
      bubbles: true,
      cancelable: true,
    });
    act(() => {
      input.dispatchEvent(enterEvent);
    });
    expect(changes).toHaveLength(1);
    expect(enterEvent.defaultPrevented).toBe(false);
  });

  it('closes on Escape and outside click, and reopens on click', () => {
    const { container, input } = renderCategorySelect();
    act(() => input.focus());
    setInputValue(input, 'rest');
    expect(input.value).toBe('rest');

    dispatchKey(input, 'Escape');
    expect(input.getAttribute('aria-expanded')).toBe('false');
    expect(input.value).toBe('');

    act(() => input.click());
    expect(input.getAttribute('aria-expanded')).toBe('true');

    const option = container.querySelector<HTMLElement>('[role="option"]')!;
    dispatchMouseDown(option);
    expect(input.getAttribute('aria-expanded')).toBe('true');

    dispatchMouseDown(document.body);
    expect(input.getAttribute('aria-expanded')).toBe('false');
  });

  it('selects on click and clears the selection', () => {
    const { container, input, changes } = renderCategorySelect();
    act(() => input.focus());

    const option = container.querySelectorAll<HTMLElement>('[role="option"]')[1];
    const mouseDownEvent = new MouseEvent('mousedown', { bubbles: true, cancelable: true });
    act(() => {
      option.dispatchEvent(mouseDownEvent);
    });
    expect(mouseDownEvent.defaultPrevented).toBe(true);
    dispatchClick(option);

    expect(changes.at(-1)).toBe('rest');
    expect(input.value).toBe('Comida / Restaurantes');
    expect(input.getAttribute('aria-expanded')).toBe('false');

    const clear = container.querySelector<HTMLButtonElement>(
      'button[aria-label="Limpiar categoría"]'
    )!;
    expect(clear).not.toBeNull();
    act(() => clear.click());
    expect(changes.at(-1)).toBeNull();
    expect(input.value).toBe('');
    expect(container.querySelector('button[aria-label="Limpiar categoría"]')).toBeNull();
  });

  it('supports required, name, error/hint, ref forwarding and disabled state', () => {
    const ref = createRef<HTMLInputElement>();
    const { container, input } = renderCategorySelect({
      initialValue: 'rest',
      id: 'category',
      name: 'category_id',
      ref,
      required: true,
      error: 'Selecciona una categoría',
      hint: 'Ayuda',
      allowClear: false,
    });

    expect(ref.current).toBe(input);
    expect(input.required).toBe(true);
    expect(input.getAttribute('aria-invalid')).toBe('true');
    expect(input.getAttribute('aria-describedby')).toBe('category-error');
    const error = document.getElementById('category-error')!;
    expect(error.getAttribute('role')).toBe('alert');
    expect(error.textContent).toBe('Selecciona una categoría');
    expect(container.textContent).not.toContain('Ayuda');
    expect(
      container.querySelector('input[type="hidden"][name="category_id"]')?.getAttribute('value')
    ).toBe('rest');
    expect(container.querySelector('button[aria-label="Limpiar categoría"]')).toBeNull();
    expect(container.querySelector('label')?.textContent).toContain('*');

    const withHint = renderCategorySelect({ id: 'category-hint', hint: 'Elige una' });
    expect(withHint.input.getAttribute('aria-describedby')).toBe('category-hint-hint');
    expect(withHint.container.textContent).toContain('Elige una');

    const disabled = renderCategorySelect({ disabled: true });
    expect(disabled.input.disabled).toBe(true);
    act(() => disabled.input.focus());
    expect(disabled.input.getAttribute('aria-expanded')).toBe('false');
  });

  it('shows a custom empty message when there are no categories or matches', () => {
    const { container, input } = renderCategorySelect({
      categoriesOverride: [],
      emptyMessage: 'No hay categorías',
    });

    act(() => input.focus());
    expect(container.querySelectorAll('[role="option"]')).toHaveLength(0);
    expect(container.querySelector('[role="listbox"]')?.textContent).toBe('No hay categorías');
    expect(input.getAttribute('aria-activedescendant')).toBeNull();

    dispatchKey(input, 'ArrowDown');
    dispatchKey(input, 'Enter');
    expect(input.getAttribute('aria-expanded')).toBe('false');
  });
});
