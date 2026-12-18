import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type FocusEvent,
  type FocusEventHandler,
  type KeyboardEvent,
  type ReactNode,
  type Ref,
} from 'react';
import { cn } from '../../lib/cn';

export interface CategorySelectNode {
  id: string;
  name: string;
  kind?: string;
  children?: CategorySelectNode[];
}

export interface CategorySelectProps {
  categories: CategorySelectNode[];
  value: string | null;
  // eslint-disable-next-line no-unused-vars -- parameter name documents the callback signature
  onChange: (value: string | null) => void;
  label?: ReactNode;
  ariaLabel?: string;
  placeholder?: string;
  hint?: ReactNode;
  error?: ReactNode;
  emptyMessage?: string;
  disabled?: boolean;
  required?: boolean;
  allowClear?: boolean;
  name?: string;
  id?: string;
  className?: string;
  ref?: Ref<HTMLInputElement>;
  onFocus?: FocusEventHandler<HTMLInputElement>;
  onBlur?: FocusEventHandler<HTMLInputElement>;
}

interface FlatCategoryOption {
  id: string;
  name: string;
  depth: number;
  pathLabels: string[];
}

interface CategoryLookup {
  parentById: Map<string, string | null>;
  childrenById: Map<string, string[]>;
  flat: FlatCategoryOption[];
}

function normalizeText(text: string): string {
  return text
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

function buildCategoryLookup(categories: CategorySelectNode[]): CategoryLookup {
  const parentById = new Map<string, string | null>();
  const childrenById = new Map<string, string[]>();
  const flat: FlatCategoryOption[] = [];

  function visit(
    nodes: CategorySelectNode[],
    parentId: string | null,
    depth: number,
    ancestors: string[]
  ) {
    for (const node of nodes) {
      parentById.set(node.id, parentId);
      const childIds = (node.children ?? []).map(child => child.id);
      childrenById.set(node.id, childIds);
      const pathLabels = [...ancestors, node.name];
      flat.push({ id: node.id, name: node.name, depth, pathLabels });
      if (node.children?.length) {
        visit(node.children, node.id, depth + 1, pathLabels);
      }
    }
  }

  visit(categories, null, 0, []);
  return { parentById, childrenById, flat };
}

function filterCategoryOptions(lookup: CategoryLookup, query: string): FlatCategoryOption[] {
  const normalizedQuery = normalizeText(query);
  if (!normalizedQuery) return lookup.flat;

  const visibleIds = new Set<string>();

  for (const option of lookup.flat) {
    if (!normalizeText(option.name).includes(normalizedQuery)) continue;

    visibleIds.add(option.id);

    let parentId = lookup.parentById.get(option.id) ?? null;
    while (parentId) {
      visibleIds.add(parentId);
      parentId = lookup.parentById.get(parentId) ?? null;
    }

    const stack = [...(lookup.childrenById.get(option.id) ?? [])];
    while (stack.length > 0) {
      const childId = stack.pop();
      if (!childId) continue;
      visibleIds.add(childId);
      stack.push(...(lookup.childrenById.get(childId) ?? []));
    }
  }

  return lookup.flat.filter(option => visibleIds.has(option.id));
}

/**
 * Accessible searchable category combobox with a tree-backed listbox.
 * Supports typing to filter, accent-insensitive search, visible hierarchy,
 * and full keyboard navigation (arrows, Home/End, PageUp/PageDown, Enter, Escape, Tab).
 */
export function CategorySelect({
  categories,
  value,
  onChange,
  label,
  ariaLabel = 'Categoría',
  placeholder = 'Buscar categoría...',
  hint,
  error,
  emptyMessage = 'Sin resultados',
  disabled = false,
  required = false,
  allowClear = true,
  name,
  id,
  className,
  ref,
  onFocus,
  onBlur,
}: CategorySelectProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const labelId = `${inputId}-label`;
  const listboxId = `${inputId}-listbox`;
  const errorId = `${inputId}-error`;
  const hintId = `${inputId}-hint`;

  const rootRef = useRef<HTMLDivElement>(null);
  const [isOpen, setIsOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(-1);

  const lookup = useMemo(() => buildCategoryLookup(categories), [categories]);
  const visibleOptions = useMemo(() => filterCategoryOptions(lookup, query), [lookup, query]);
  const selectedOption = value ? (lookup.flat.find(option => option.id === value) ?? null) : null;
  const selectedLabel = selectedOption ? selectedOption.pathLabels.join(' / ') : '';

  const activeOption =
    isOpen && activeIndex >= 0 && activeIndex < visibleOptions.length
      ? visibleOptions[activeIndex]
      : undefined;
  const activeOptionId = activeOption ? `${listboxId}-option-${activeIndex}` : undefined;

  useEffect(() => {
    if (!isOpen) return undefined;

    function handleDocumentMouseDown(event: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setIsOpen(false);
        setQuery('');
        setActiveIndex(-1);
      }
    }

    document.addEventListener('mousedown', handleDocumentMouseDown);
    return () => document.removeEventListener('mousedown', handleDocumentMouseDown);
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen || !activeOptionId) return;
    const activeElement = document.getElementById(activeOptionId);
    activeElement?.scrollIntoView?.({ block: 'nearest' });
  }, [isOpen, activeOptionId]);

  function openList(options?: { fromEnd?: boolean }) {
    setQuery('');
    setIsOpen(true);
    if (lookup.flat.length === 0) {
      setActiveIndex(-1);
      return;
    }
    const selectedIndex = value ? lookup.flat.findIndex(option => option.id === value) : -1;
    if (selectedIndex >= 0) {
      setActiveIndex(selectedIndex);
    } else {
      setActiveIndex(options?.fromEnd ? lookup.flat.length - 1 : 0);
    }
  }

  function closeList() {
    setIsOpen(false);
    setQuery('');
    setActiveIndex(-1);
  }

  function selectOption(option: FlatCategoryOption) {
    onChange(option.id);
    closeList();
  }

  function moveActiveClamped(delta: number) {
    const optionCount = visibleOptions.length;
    if (optionCount === 0) {
      setActiveIndex(-1);
      return;
    }
    setActiveIndex(current => {
      const start = current >= 0 && current < optionCount ? current : 0;
      return Math.min(Math.max(start + delta, 0), optionCount - 1);
    });
  }

  function moveActive(delta: number) {
    const optionCount = visibleOptions.length;
    if (optionCount === 0) {
      setActiveIndex(-1);
      return;
    }
    setActiveIndex(current => {
      const start = current >= 0 && current < optionCount ? current : delta > 0 ? -1 : 0;
      return (((start + delta) % optionCount) + optionCount) % optionCount;
    });
  }

  function handleFocus(event: FocusEvent<HTMLInputElement>) {
    if (!disabled && !isOpen) openList();
    onFocus?.(event);
  }

  function handleBlur(event: FocusEvent<HTMLInputElement>) {
    onBlur?.(event);
  }

  function handleChange(event: ChangeEvent<HTMLInputElement>) {
    const rawValue = event.target.value;
    let nextQuery = rawValue;
    if (!isOpen && selectedLabel && rawValue.includes(selectedLabel)) {
      nextQuery = rawValue.replace(selectedLabel, '');
    }
    setQuery(nextQuery);
    if (!isOpen) setIsOpen(true);
    setActiveIndex(0);
  }

  function handleClick() {
    if (!disabled && !isOpen) openList();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing) return;

    switch (event.key) {
      case 'ArrowDown':
        event.preventDefault();
        if (isOpen) moveActive(1);
        else openList();
        break;
      case 'ArrowUp':
        event.preventDefault();
        if (isOpen) moveActive(-1);
        else openList({ fromEnd: true });
        break;
      case 'Home':
        if (isOpen) {
          event.preventDefault();
          setActiveIndex(visibleOptions.length > 0 ? 0 : -1);
        }
        break;
      case 'End':
        if (isOpen) {
          event.preventDefault();
          setActiveIndex(visibleOptions.length > 0 ? visibleOptions.length - 1 : -1);
        }
        break;
      case 'PageDown':
        if (isOpen) {
          event.preventDefault();
          moveActiveClamped(10);
        }
        break;
      case 'PageUp':
        if (isOpen) {
          event.preventDefault();
          moveActiveClamped(-10);
        }
        break;
      case 'Enter':
        if (isOpen) {
          event.preventDefault();
          if (activeOption) selectOption(activeOption);
          else closeList();
        }
        break;
      case 'Escape':
        if (isOpen) {
          event.preventDefault();
          closeList();
        }
        break;
      case 'Tab':
        if (isOpen) closeList();
        break;
      default:
        break;
    }
  }

  function handleClear() {
    onChange(null);
    setQuery('');
    if (isOpen) setActiveIndex(lookup.flat.length > 0 ? 0 : -1);
  }

  const showHint = Boolean(hint && !error);
  const describedByIds = [showHint ? hintId : undefined, error ? errorId : undefined]
    .filter(Boolean)
    .join(' ');
  const isInvalid = Boolean(error);

  return (
    <div className={cn('w-full', className)}>
      {label && (
        <label
          id={labelId}
          htmlFor={inputId}
          className="mb-1 block text-sm font-medium text-ink dark:text-ink-dark"
        >
          {label}
          {required && (
            <span className="text-coral dark:text-coral-dark-mode" aria-hidden="true">
              {' '}
              *
            </span>
          )}
        </label>
      )}

      <div ref={rootRef} className="relative">
        <div
          className={cn(
            'flex items-center gap-2 rounded-lg border bg-paper px-4 py-3 transition-colors focus-within:ring-2 dark:bg-paper-dark',
            isInvalid
              ? 'border-coral focus-within:ring-coral dark:border-coral-dark-mode'
              : 'border-border focus-within:border-transparent focus-within:ring-sky dark:border-border-dark',
            disabled && 'cursor-not-allowed opacity-50'
          )}
        >
          <input
            ref={ref}
            id={inputId}
            type="text"
            role="combobox"
            name={name}
            value={isOpen ? query : selectedLabel}
            placeholder={placeholder}
            disabled={disabled}
            required={required}
            autoComplete="off"
            spellCheck={false}
            aria-label={!label ? ariaLabel : undefined}
            aria-expanded={isOpen}
            aria-controls={listboxId}
            aria-autocomplete="list"
            aria-haspopup="listbox"
            aria-activedescendant={activeOptionId}
            aria-invalid={isInvalid ? true : undefined}
            aria-describedby={describedByIds || undefined}
            onFocus={handleFocus}
            onBlur={handleBlur}
            onChange={handleChange}
            onClick={handleClick}
            onKeyDown={handleKeyDown}
            className="w-full min-w-0 bg-transparent p-0 text-ink placeholder-ink-muted focus:outline-none disabled:cursor-not-allowed dark:text-ink-dark dark:placeholder-ink-muted-dark"
          />

          {allowClear && value && !disabled && (
            <button
              type="button"
              aria-label="Limpiar categoría"
              onMouseDown={event => event.preventDefault()}
              onClick={handleClear}
              className="shrink-0 rounded p-1 text-ink-muted transition-colors hover:bg-paper-muted hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky dark:text-ink-muted-dark dark:hover:bg-paper-muted-dark dark:hover:text-ink-dark"
            >
              <svg
                className="h-4 w-4"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                aria-hidden="true"
              >
                <path strokeLinecap="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          )}

          <svg
            className={cn(
              'h-4 w-4 shrink-0 text-ink-muted transition-transform dark:text-ink-muted-dark',
              isOpen && 'rotate-180'
            )}
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            aria-hidden="true"
          >
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
          </svg>
        </div>

        {isOpen && (
          <ul
            id={listboxId}
            role="listbox"
            aria-labelledby={label ? labelId : undefined}
            aria-label={label ? undefined : ariaLabel}
            className="absolute z-20 mt-1 max-h-60 w-full overflow-auto rounded-lg border border-border bg-paper p-1 shadow-lg dark:border-border-dark dark:bg-paper-dark"
          >
            {visibleOptions.length === 0 ? (
              <li
                role="presentation"
                className="px-3 py-2 text-sm text-ink-muted dark:text-ink-muted-dark"
              >
                {emptyMessage}
              </li>
            ) : (
              visibleOptions.map((option, index) => {
                const isSelected = option.id === value;
                const isActive = index === activeIndex;
                return (
                  // Keyboard interaction is handled by the combobox input via aria-activedescendant.
                  // eslint-disable-next-line jsx-a11y/click-events-have-key-events
                  <li
                    key={option.id}
                    id={`${listboxId}-option-${index}`}
                    role="option"
                    aria-selected={isSelected}
                    onMouseDown={event => event.preventDefault()}
                    onMouseEnter={() => setActiveIndex(index)}
                    onClick={() => selectOption(option)}
                    className={cn(
                      'flex cursor-pointer select-none items-center justify-between gap-2 rounded-md px-3 py-2 text-sm',
                      isActive
                        ? 'bg-sky-light text-sky-dark dark:bg-sky-dark/20 dark:text-sky-dark-mode'
                        : 'text-ink dark:text-ink-dark',
                      isSelected && 'font-medium'
                    )}
                  >
                    <span
                      className="flex min-w-0 items-center gap-1.5"
                      style={{ paddingLeft: `${option.depth * 18}px` }}
                    >
                      {option.depth > 0 && (
                        <span
                          className="text-ink-muted dark:text-ink-muted-dark"
                          aria-hidden="true"
                        >
                          ↳
                        </span>
                      )}
                      <span className="truncate">
                        {option.depth > 0 && (
                          <span className="sr-only">
                            {option.pathLabels.slice(0, -1).join(' / ')} /{' '}
                          </span>
                        )}
                        {option.name}
                      </span>
                    </span>
                    {isSelected && (
                      <svg
                        className="h-4 w-4 shrink-0 text-sky dark:text-sky-dark-mode"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        aria-hidden="true"
                      >
                        <path
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          strokeWidth={2}
                          d="M5 13l4 4L19 7"
                        />
                      </svg>
                    )}
                  </li>
                );
              })
            )}
          </ul>
        )}
      </div>

      {name && <input type="hidden" name={name} value={value ?? ''} />}

      {showHint && (
        <p id={hintId} className="mt-1 text-xs text-ink-muted dark:text-ink-muted-dark">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} role="alert" className="mt-1 text-sm text-coral dark:text-coral-dark-mode">
          {error}
        </p>
      )}
    </div>
  );
}
