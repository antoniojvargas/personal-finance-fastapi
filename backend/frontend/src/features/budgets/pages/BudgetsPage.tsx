import { type FormEvent, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, getErrorMessage, isApiError } from '../../../api/client';
import { queryKeys } from '../../../api/keys';
import type { components } from '../../../api/types';
import {
  Button,
  CategorySelect,
  Dialog,
  EmptyState,
  MoneyInput,
  Skeleton,
  Toast,
  type CategorySelectNode,
  type ToastVariant,
} from '../../../components/ui';
import { useMe } from '../../auth/hooks/useMe';
import { cn } from '../../../lib/cn';
import { formatMoney } from '../../../lib/money';

type Budget = components['schemas']['BudgetOut'];
type BudgetCreate = components['schemas']['BudgetCreate'];
type BudgetUpdate = components['schemas']['BudgetUpdate'];
type BudgetListResponse = components['schemas']['BudgetListResponse'];
type CategoryTree = components['schemas']['CategoryTreeOut'];

type BudgetThresholdStatus = 'on_track' | 'warning' | 'exceeded';

type ToastState = {
  variant: ToastVariant;
  title: string;
  message: string;
};

function getCurrentMonth(): string {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  return `${year}-${month}`;
}

function shiftMonth(monthStr: string, delta: number): string {
  const [yearPart, monthPart] = monthStr.split('-').map(Number);
  if (!yearPart || !monthPart) return getCurrentMonth();
  const date = new Date(yearPart, monthPart - 1 + delta, 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
}

function formatMonthLabel(monthStr: string): string {
  const [yearPart, monthPart] = monthStr.split('-').map(Number);
  if (!yearPart || !monthPart) return monthStr;
  const date = new Date(yearPart, monthPart - 1, 1);
  return new Intl.DateTimeFormat('es-ES', {
    month: 'long',
    year: 'numeric',
  }).format(date);
}

/**
 * Computes percentage spent and threshold status:
 * - exceeded (> 100%): coral
 * - warning (>= 80% and <= 100%): amber
 * - on_track (< 80%): mint
 */
function getBudgetProgress(
  spentMinor: number,
  limitMinor: number
): { percentage: number; barPercent: number; status: BudgetThresholdStatus } {
  if (limitMinor <= 0) {
    if (spentMinor > 0) {
      return { percentage: 100, barPercent: 100, status: 'exceeded' };
    }
    return { percentage: 0, barPercent: 0, status: 'on_track' };
  }

  const percentage = (spentMinor / limitMinor) * 100;
  const barPercent = Math.min(100, Math.max(0, Math.round(percentage)));

  if (spentMinor > limitMinor) {
    return { percentage, barPercent: 100, status: 'exceeded' };
  }
  if (percentage >= 80) {
    return { percentage, barPercent, status: 'warning' };
  }
  return { percentage, barPercent, status: 'on_track' };
}

function getStatusStyles(status: BudgetThresholdStatus): {
  label: string;
  badgeClass: string;
  barClass: string;
  cardAccentClass: string;
} {
  switch (status) {
    case 'exceeded':
      return {
        label: 'Superado',
        badgeClass: 'bg-coral-light text-coral dark:bg-coral-dark/20 dark:text-coral-dark-mode',
        barClass: 'bg-coral',
        cardAccentClass: 'border-coral/40 dark:border-coral-dark/50',
      };
    case 'warning':
      return {
        label: 'Aviso ≥ 80%',
        badgeClass: 'bg-amber-light text-amber dark:bg-amber-dark/20 dark:text-amber-dark-mode',
        barClass: 'bg-amber',
        cardAccentClass: 'border-amber/40 dark:border-amber-dark/50',
      };
    case 'on_track':
    default:
      return {
        label: 'En presupuesto',
        badgeClass: 'bg-mint-light text-mint dark:bg-mint-dark/20 dark:text-mint-dark-mode',
        barClass: 'bg-mint',
        cardAccentClass: 'border-border dark:border-border-dark',
      };
  }
}

function toCategorySelectNodes(categories: CategoryTree[]): CategorySelectNode[] {
  return categories.map(cat => ({
    id: cat.id,
    name: cat.name,
    kind: cat.kind === 'income' ? 'income' : 'expense',
    children: cat.children ? toCategorySelectNodes(cat.children) : [],
  }));
}

function filterExpenseCategories(nodes: CategorySelectNode[]): CategorySelectNode[] {
  return nodes
    .filter(node => node.kind === 'expense')
    .map(node => ({
      ...node,
      children: node.children ? filterExpenseCategories(node.children) : [],
    }));
}

interface BudgetCardProps {
  budget: Budget;
  currency: string;
  isUpdating: boolean;
  isDeleting: boolean;
  // eslint-disable-next-line no-unused-vars -- parameter name documents callback
  onUpdateLimit: (budgetId: string, limitMinor: number) => Promise<void>;
  // eslint-disable-next-line no-unused-vars -- parameter name documents callback
  onDelete: (budgetId: string) => void;
}

function BudgetCard({
  budget,
  currency,
  isUpdating,
  isDeleting,
  onUpdateLimit,
  onDelete,
}: BudgetCardProps) {
  const [isEditing, setIsEditing] = useState(false);
  const [draftLimitMinor, setDraftLimitMinor] = useState<number | null>(budget.limit_minor);
  const [editError, setEditError] = useState<string | null>(null);

  const progress = getBudgetProgress(budget.spent_minor, budget.limit_minor);
  const styles = getStatusStyles(progress.status);
  const remainingMinor = budget.limit_minor - budget.spent_minor;
  const roundedPercent = Math.round(progress.percentage);

  function startEditing() {
    setDraftLimitMinor(budget.limit_minor);
    setEditError(null);
    setIsEditing(true);
  }

  function cancelEditing() {
    setIsEditing(false);
    setEditError(null);
    setDraftLimitMinor(budget.limit_minor);
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (draftLimitMinor === null || draftLimitMinor < 0) {
      setEditError('Introduce un límite válido mayor o igual a 0.');
      return;
    }
    setEditError(null);
    try {
      await onUpdateLimit(budget.id, draftLimitMinor);
      setIsEditing(false);
    } catch (error) {
      setEditError(isApiError(error) ? getErrorMessage(error) : 'No se pudo actualizar el límite.');
    }
  }

  return (
    <article
      className={cn(
        'flex flex-col justify-between rounded-xl border bg-paper p-5 transition-colors dark:bg-paper-dark',
        styles.cardAccentClass
      )}
    >
      <div>
        <div className="mb-4 flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h3 className="truncate text-base font-semibold text-ink dark:text-ink-dark">
              {budget.category_name || 'Categoría'}
            </h3>
            <p className="text-xs text-ink-muted dark:text-ink-muted-dark">
              {roundedPercent}% utilizado
            </p>
          </div>
          <span
            className={cn(
              'inline-flex shrink-0 items-center rounded-full px-2.5 py-0.5 text-xs font-semibold',
              styles.badgeClass
            )}
          >
            {styles.label}
          </span>
        </div>

        {/* Progress Bar */}
        <div className="mb-4 space-y-2">
          <div className="flex items-baseline justify-between text-sm">
            <span className="text-ink-muted dark:text-ink-muted-dark">Gastado</span>
            <span className="font-mono font-semibold tabular-nums text-ink dark:text-ink-dark">
              {formatMoney(budget.spent_minor, currency)}
            </span>
          </div>

          <div
            role="progressbar"
            aria-label={`Progreso de ${budget.category_name || 'categoría'}`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progress.barPercent}
            data-status={progress.status}
            className="h-2.5 w-full overflow-hidden rounded-full bg-paper-muted dark:bg-paper-dark/80"
          >
            <div
              className={cn('h-full rounded-full transition-all duration-300', styles.barClass)}
              style={{ width: `${progress.barPercent}%` }}
            />
          </div>

          <div className="flex items-center justify-between text-xs text-ink-muted dark:text-ink-muted-dark">
            <span>
              Límite:{' '}
              <span className="font-mono tabular-nums text-ink dark:text-ink-dark">
                {formatMoney(budget.limit_minor, currency)}
              </span>
            </span>
            {remainingMinor < 0 ? (
              <span className="font-medium text-coral dark:text-coral-dark-mode">
                Excedido en{' '}
                <span className="font-mono tabular-nums">
                  {formatMoney(Math.abs(remainingMinor), currency)}
                </span>
              </span>
            ) : (
              <span>
                Restante:{' '}
                <span className="font-mono tabular-nums text-ink dark:text-ink-dark">
                  {formatMoney(remainingMinor, currency)}
                </span>
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Limit editor / actions */}
      <div className="border-t border-border pt-3 dark:border-border-dark">
        {isEditing ? (
          <form onSubmit={handleSave} className="space-y-3" noValidate>
            <div>
              <label
                htmlFor={`budget-limit-${budget.id}`}
                className="mb-1 block text-xs font-medium text-ink-muted dark:text-ink-muted-dark"
              >
                Nuevo límite ({currency})
              </label>
              <MoneyInput
                id={`budget-limit-${budget.id}`}
                currency={currency}
                valueMinor={draftLimitMinor}
                onChangeMinor={setDraftLimitMinor}
                allowNegative={false}
                disabled={isUpdating}
                aria-label={`Nuevo límite para ${budget.category_name}`}
              />
            </div>

            {editError && (
              <p role="alert" className="text-xs text-coral dark:text-coral-dark-mode">
                {editError}
              </p>
            )}

            <div className="flex items-center justify-end gap-2">
              <Button variant="ghost" size="sm" onClick={cancelEditing} disabled={isUpdating}>
                Cancelar
              </Button>
              <Button type="submit" size="sm" isLoading={isUpdating}>
                Guardar
              </Button>
            </div>
          </form>
        ) : (
          <div className="flex items-center justify-between gap-2">
            <Button variant="secondary" size="sm" onClick={startEditing} disabled={isDeleting}>
              Editar límite
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => onDelete(budget.id)}
              disabled={isDeleting}
              aria-label={`Eliminar presupuesto de ${budget.category_name}`}
            >
              Eliminar
            </Button>
          </div>
        )}
      </div>
    </article>
  );
}

/**
 * Budgets Page - Monthly category budgets with threshold progress bars and limit editing.
 */
export default function BudgetsPage() {
  const queryClient = useQueryClient();
  const { data: user } = useMe();
  const currency = user?.base_currency ?? 'EUR';

  const [month, setMonth] = useState<string>(getCurrentMonth);
  const [createOpen, setCreateOpen] = useState(false);
  const [newCategoryId, setNewCategoryId] = useState<string | null>(null);
  const [newLimitMinor, setNewLimitMinor] = useState<number | null>(null);
  const [createError, setCreateError] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastState | null>(null);

  const budgetsQuery = useQuery({
    queryKey: queryKeys.budgets.all({ period: month }),
    queryFn: () => api.get<BudgetListResponse>('/api/budgets', { month }),
    staleTime: 30_000,
  });

  const categoriesQuery = useQuery({
    queryKey: queryKeys.categories.all(),
    queryFn: () => api.get<CategoryTree[]>('/api/categories'),
    staleTime: 60_000,
  });

  const updateBudgetMutation = useMutation({
    mutationFn: ({ budgetId, payload }: { budgetId: string; payload: BudgetUpdate }) =>
      api.patch<Budget>(`/api/budgets/${budgetId}`, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.budgets.all({ period: month }) });
      setToast({
        variant: 'success',
        title: 'Límite actualizado',
        message: 'El límite del presupuesto se ha guardado correctamente.',
      });
    },
  });

  const createBudgetMutation = useMutation({
    mutationFn: (payload: BudgetCreate) => api.post<Budget>('/api/budgets', payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.budgets.all({ period: month }) });
      setCreateOpen(false);
      setNewCategoryId(null);
      setNewLimitMinor(null);
      setCreateError(null);
      setToast({
        variant: 'success',
        title: 'Presupuesto creado',
        message: `Se ha añadido el presupuesto para ${formatMonthLabel(month)}.`,
      });
    },
    onError: error => {
      setCreateError(
        isApiError(error) ? getErrorMessage(error) : 'No se pudo crear el presupuesto.'
      );
    },
  });

  const deleteBudgetMutation = useMutation({
    mutationFn: (budgetId: string) => api.delete(`/api/budgets/${budgetId}`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.budgets.all({ period: month }) });
      setToast({
        variant: 'info',
        title: 'Presupuesto eliminado',
        message: 'El presupuesto se ha eliminado del mes seleccionado.',
      });
    },
    onError: error => {
      setToast({
        variant: 'error',
        title: 'Error al eliminar',
        message: isApiError(error) ? getErrorMessage(error) : 'No se pudo eliminar el presupuesto.',
      });
    },
  });

  const budgets = useMemo<Budget[]>(
    () => budgetsQuery.data?.budgets ?? [],
    [budgetsQuery.data?.budgets]
  );

  const expenseCategories = useMemo(
    () => filterExpenseCategories(toCategorySelectNodes(categoriesQuery.data ?? [])),
    [categoriesQuery.data]
  );

  const totals = useMemo(() => {
    let limitMinor = 0;
    let spentMinor = 0;
    let warnings = 0;
    let exceeded = 0;

    for (const budget of budgets) {
      limitMinor += budget.limit_minor;
      spentMinor += budget.spent_minor;
      const { status } = getBudgetProgress(budget.spent_minor, budget.limit_minor);
      if (status === 'warning') warnings += 1;
      if (status === 'exceeded') exceeded += 1;
    }

    return {
      limitMinor,
      spentMinor,
      remainingMinor: limitMinor - spentMinor,
      warnings,
      exceeded,
    };
  }, [budgets]);

  async function handleUpdateLimit(budgetId: string, limitMinor: number) {
    await updateBudgetMutation.mutateAsync({
      budgetId,
      payload: { limit_minor: limitMinor },
    });
  }

  function handleCreateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!newCategoryId) {
      setCreateError('Selecciona una categoría de gasto.');
      return;
    }
    if (newLimitMinor === null || newLimitMinor < 0) {
      setCreateError('Introduce un límite válido mayor o igual a 0.');
      return;
    }
    setCreateError(null);
    createBudgetMutation.mutate({
      category_id: newCategoryId,
      month,
      limit_minor: newLimitMinor,
    });
  }

  return (
    <div className="space-y-6">
      {/* Header + Month Selector */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark">Presupuestos</h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Controla tus límites mensuales por categoría ({formatMonthLabel(month)})
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {/* Month selector */}
          <div className="inline-flex items-center gap-1 rounded-lg border border-border bg-paper p-1 dark:border-border-dark dark:bg-paper-dark">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setMonth(prev => shiftMonth(prev, -1))}
              aria-label="Mes anterior"
            >
              ‹
            </Button>
            <input
              type="month"
              aria-label="Mes"
              value={month}
              onChange={event => {
                if (event.target.value) {
                  setMonth(event.target.value);
                }
              }}
              className="rounded-md bg-transparent px-2 py-1 text-sm font-medium text-ink focus:outline-none focus:ring-2 focus:ring-sky dark:text-ink-dark"
            />
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setMonth(prev => shiftMonth(prev, 1))}
              aria-label="Mes siguiente"
            >
              ›
            </Button>
          </div>

          <Button
            onClick={() => {
              setCreateError(null);
              setCreateOpen(true);
            }}
          >
            Nuevo presupuesto
          </Button>
        </div>
      </div>

      {/* Summary Cards */}
      {!budgetsQuery.isLoading && budgets.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="rounded-xl border border-border bg-paper p-4 dark:border-border-dark dark:bg-paper-dark">
            <p className="text-xs font-medium text-ink-muted dark:text-ink-muted-dark">
              Presupuesto total
            </p>
            <p className="mt-1 font-mono text-xl font-semibold tabular-nums text-ink dark:text-ink-dark">
              {formatMoney(totals.limitMinor, currency)}
            </p>
          </div>
          <div className="rounded-xl border border-border bg-paper p-4 dark:border-border-dark dark:bg-paper-dark">
            <p className="text-xs font-medium text-ink-muted dark:text-ink-muted-dark">
              Gastado en el mes
            </p>
            <p className="mt-1 font-mono text-xl font-semibold tabular-nums text-ink dark:text-ink-dark">
              {formatMoney(totals.spentMinor, currency)}
            </p>
          </div>
          <div className="rounded-xl border border-border bg-paper p-4 dark:border-border-dark dark:bg-paper-dark">
            <p className="text-xs font-medium text-ink-muted dark:text-ink-muted-dark">
              {totals.remainingMinor < 0 ? 'Excedido total' : 'Disponible'}
            </p>
            <p
              className={cn(
                'mt-1 font-mono text-xl font-semibold tabular-nums',
                totals.remainingMinor < 0
                  ? 'text-coral dark:text-coral-dark-mode'
                  : 'text-mint dark:text-mint-dark-mode'
              )}
            >
              {formatMoney(Math.abs(totals.remainingMinor), currency)}
            </p>
          </div>
        </div>
      )}

      {/* Loading / Error / Empty / Grid */}
      {budgetsQuery.isLoading ? (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3" aria-busy="true">
          {[1, 2, 3].map(item => (
            <div
              key={item}
              className="rounded-xl border border-border bg-paper p-5 dark:border-border-dark dark:bg-paper-dark"
            >
              <Skeleton variant="text" className="mb-3 h-5 w-1/2" />
              <Skeleton variant="rectangular" className="mb-3 h-3 w-full" />
              <Skeleton variant="text" className="h-4 w-2/3" />
            </div>
          ))}
        </div>
      ) : budgetsQuery.isError ? (
        <div role="alert" className="rounded-xl border border-coral/30 bg-coral-light/10 p-5">
          <p className="text-sm text-coral dark:text-coral-dark-mode">
            {isApiError(budgetsQuery.error)
              ? getErrorMessage(budgetsQuery.error)
              : 'No se pudieron cargar los presupuestos.'}
          </p>
        </div>
      ) : budgets.length === 0 ? (
        <EmptyState
          title="No hay presupuestos para este mes"
          description={`Crea un límite de gasto por categoría para ${formatMonthLabel(month)}.`}
          action={
            <Button
              onClick={() => {
                setCreateError(null);
                setCreateOpen(true);
              }}
            >
              Crear presupuesto
            </Button>
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {budgets.map(budget => (
            <BudgetCard
              key={budget.id}
              budget={budget}
              currency={currency}
              isUpdating={
                updateBudgetMutation.isPending &&
                updateBudgetMutation.variables?.budgetId === budget.id
              }
              isDeleting={
                deleteBudgetMutation.isPending && deleteBudgetMutation.variables === budget.id
              }
              onUpdateLimit={handleUpdateLimit}
              onDelete={budgetId => deleteBudgetMutation.mutate(budgetId)}
            />
          ))}
        </div>
      )}

      {/* Create Budget Dialog */}
      <Dialog
        open={createOpen}
        onClose={() => {
          if (!createBudgetMutation.isPending) {
            setCreateOpen(false);
          }
        }}
        title="Nuevo presupuesto"
        description={`Define un límite mensual para ${formatMonthLabel(month)}.`}
      >
        <form onSubmit={handleCreateSubmit} className="space-y-4" noValidate>
          <CategorySelect
            id="new-budget-category"
            label="Categoría"
            categories={expenseCategories}
            value={newCategoryId}
            onChange={setNewCategoryId}
            placeholder="Selecciona una categoría de gasto"
          />

          <div>
            <label
              htmlFor="new-budget-limit"
              className="mb-1.5 block text-sm font-medium text-ink dark:text-ink-dark"
            >
              Límite mensual ({currency})
            </label>
            <MoneyInput
              id="new-budget-limit"
              currency={currency}
              valueMinor={newLimitMinor}
              onChangeMinor={setNewLimitMinor}
              allowNegative={false}
              disabled={createBudgetMutation.isPending}
            />
          </div>

          {createError && (
            <p role="alert" className="text-sm text-coral dark:text-coral-dark-mode">
              {createError}
            </p>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button
              variant="secondary"
              onClick={() => setCreateOpen(false)}
              disabled={createBudgetMutation.isPending}
            >
              Cancelar
            </Button>
            <Button type="submit" isLoading={createBudgetMutation.isPending}>
              Crear presupuesto
            </Button>
          </div>
        </form>
      </Dialog>

      {toast && (
        <div className="fixed bottom-4 right-4 z-50">
          <Toast variant={toast.variant} title={toast.title} onDismiss={() => setToast(null)}>
            {toast.message}
          </Toast>
        </div>
      )}
    </div>
  );
}
