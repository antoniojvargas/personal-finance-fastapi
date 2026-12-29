import {
  type ChangeEvent,
  type DragEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, getErrorMessage, isApiError } from '../../../api/client';
import { queryKeys } from '../../../api/keys';
import type { components } from '../../../api/types';
import { Button, EmptyState, Skeleton, Toast, type ToastVariant } from '../../../components/ui';
import {
  useRealtime,
  type ImportProgressPayload,
  type RealtimeMessage,
} from '../../../hooks/useRealtime';
import { cn } from '../../../lib/cn';

type Account = components['schemas']['AccountOut'];
type AccountListResponse = components['schemas']['AccountListResponse'];
type ImportPreviewResponse = components['schemas']['ImportPreviewResponse'];
type ImportCreateResponse = components['schemas']['ImportCreateResponse'];
type ImportStatusResponse = components['schemas']['ImportStatusResponse'];

type WizardStep = 1 | 2 | 3;
type AmountMode = 'single' | 'split';

interface ColumnMappingState {
  date: string;
  description: string;
  amount: string;
  debit: string;
  credit: string;
  category: string;
}

type ToastState = {
  variant: ToastVariant;
  title: string;
  message: string;
};

const EMPTY_MAPPING: ColumnMappingState = {
  date: '',
  description: '',
  amount: '',
  debit: '',
  credit: '',
  category: '',
};

const WIZARD_STEPS: ReadonlyArray<{ step: WizardStep; title: string; description: string }> = [
  { step: 1, title: 'Subir archivo', description: 'Selecciona tu extracto CSV' },
  { step: 2, title: 'Confirmar mapeo', description: 'Verifica columnas en la vista previa' },
  { step: 3, title: 'Progreso', description: 'Sigue el estado de la importación' },
];

const FIELD_BADGE_LABELS: Record<keyof ColumnMappingState, string> = {
  date: 'Fecha',
  description: 'Descripción',
  amount: 'Importe',
  debit: 'Cargo',
  credit: 'Abono',
  category: 'Categoría',
};

const TERMINAL_STATUSES = new Set(['done', 'failed']);

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDateTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat('es-ES', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date);
}

function extractFilename(filePath: string | null): string {
  if (!filePath) return 'Archivo CSV';
  const parts = filePath.split('/');
  return parts[parts.length - 1] || filePath;
}

function getStatusMeta(status: string): {
  label: string;
  badgeClass: string;
  barClass: string;
} {
  switch (status) {
    case 'running':
      return {
        label: 'Procesando',
        badgeClass: 'bg-sky-light text-sky dark:bg-sky-dark/20 dark:text-sky-dark-mode',
        barClass: 'bg-sky',
      };
    case 'done':
      return {
        label: 'Completado',
        badgeClass: 'bg-mint-light text-mint dark:bg-mint-dark/20 dark:text-mint-dark-mode',
        barClass: 'bg-mint',
      };
    case 'failed':
      return {
        label: 'Fallido',
        badgeClass: 'bg-coral-light text-coral dark:bg-coral-dark/20 dark:text-coral-dark-mode',
        barClass: 'bg-coral',
      };
    case 'pending':
    default:
      return {
        label: 'Pendiente',
        badgeClass: 'bg-amber-light text-amber dark:bg-amber-dark/20 dark:text-amber-dark-mode',
        barClass: 'bg-amber',
      };
  }
}

function buildInitialMapping(suggested: Record<string, string>): {
  mapping: ColumnMappingState;
  amountMode: AmountMode;
} {
  const hasSplit = Boolean(suggested.debit || suggested.credit) && !suggested.amount;
  return {
    amountMode: hasSplit ? 'split' : 'single',
    mapping: {
      date: suggested.date ?? '',
      description: suggested.description ?? '',
      amount: suggested.amount ?? '',
      debit: suggested.debit ?? '',
      credit: suggested.credit ?? '',
      category: suggested.category ?? '',
    },
  };
}

function buildMappingPayload(
  mapping: ColumnMappingState,
  amountMode: AmountMode
): Record<string, string> {
  const payload: Record<string, string> = {};
  if (mapping.date) payload.date = mapping.date;
  if (mapping.description) payload.description = mapping.description;
  if (amountMode === 'single') {
    if (mapping.amount) payload.amount = mapping.amount;
  } else {
    if (mapping.debit) payload.debit = mapping.debit;
    if (mapping.credit) payload.credit = mapping.credit;
  }
  if (mapping.category) payload.category = mapping.category;
  return payload;
}

function validateMapping(
  mapping: ColumnMappingState,
  amountMode: AmountMode,
  accountId: string
): string | null {
  if (!accountId) {
    return 'Selecciona la cuenta de destino para la importación.';
  }
  if (!mapping.date) {
    return 'Debes asignar una columna para la fecha.';
  }
  if (amountMode === 'single' && !mapping.amount) {
    return 'Debes asignar una columna para el importe.';
  }
  if (amountMode === 'split' && !mapping.debit && !mapping.credit) {
    return 'Debes asignar al menos una columna de cargo o abono.';
  }

  const activeFields: Array<keyof ColumnMappingState> =
    amountMode === 'single'
      ? ['date', 'description', 'amount', 'category']
      : ['date', 'description', 'debit', 'credit', 'category'];

  const usedColumns = new Map<string, keyof ColumnMappingState>();
  for (const field of activeFields) {
    const col = mapping[field];
    if (!col) continue;
    const existing = usedColumns.get(col);
    if (existing) {
      return `La columna "${col}" está asignada a ${FIELD_BADGE_LABELS[existing]} y ${FIELD_BADGE_LABELS[field]}.`;
    }
    usedColumns.set(col, field);
  }

  return null;
}

function getProgressPercent(
  job: { status: string; total: number; processed: number } | null | undefined
): number {
  if (!job) return 0;
  if (job.total > 0) {
    return Math.min(100, Math.round((job.processed / job.total) * 100));
  }
  if (job.status === 'done') return 100;
  return 0;
}

const SELECT_CLASS =
  'w-full rounded-lg border border-border bg-paper px-3 py-2 text-sm text-ink transition-colors focus:border-transparent focus:outline-none focus:ring-2 focus:ring-sky dark:border-border-dark dark:bg-paper-dark dark:text-ink-dark';

/**
 * Imports Page - 3-step CSV import wizard (upload, preview & column mapping, progress).
 */
export default function ImportsPage() {
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const completedJobsRef = useRef<Set<string>>(new Set());

  const [step, setStep] = useState<WizardStep>(1);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);

  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null);
  const [amountMode, setAmountMode] = useState<AmountMode>('single');
  const [mapping, setMapping] = useState<ColumnMappingState>(EMPTY_MAPPING);
  const [accountId, setAccountId] = useState<string>('');
  const [mappingError, setMappingError] = useState<string | null>(null);

  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [activeFileName, setActiveFileName] = useState<string | null>(null);
  const [liveProgress, setLiveProgress] = useState<ImportProgressPayload | null>(null);
  const [toast, setToast] = useState<ToastState | null>(null);

  const handleRealtimeMessage = useCallback(
    (message: RealtimeMessage) => {
      if (message.type !== 'import_progress' || !activeJobId) return;
      const payload = message.payload;
      if (payload.job_id !== activeJobId) return;

      setLiveProgress(payload);

      queryClient.setQueryData<ImportStatusResponse | undefined>(
        queryKeys.imports.detail(activeJobId),
        previous =>
          previous
            ? {
                ...previous,
                status: payload.status,
                total: payload.total,
                processed: payload.processed,
                inserted: payload.inserted,
                duplicates: payload.duplicates,
              }
            : previous
      );

      if (TERMINAL_STATUSES.has(payload.status)) {
        void queryClient.invalidateQueries({ queryKey: queryKeys.imports.detail(activeJobId) });
      }
    },
    [activeJobId, queryClient]
  );

  const { status: realtimeStatus } = useRealtime({
    enabled: step === 3 && activeJobId !== null,
    onMessage: handleRealtimeMessage,
  });

  const accountsQuery = useQuery({
    queryKey: queryKeys.accounts.all({ include_archived: false }),
    queryFn: () => api.get<AccountListResponse>('/api/accounts', { include_archived: false }),
    staleTime: 30_000,
  });

  const importsQuery = useQuery({
    queryKey: queryKeys.imports.all(),
    queryFn: () => api.get<ImportStatusResponse[]>('/api/imports'),
    staleTime: 15_000,
  });

  const jobStatusQuery = useQuery({
    queryKey: activeJobId
      ? queryKeys.imports.detail(activeJobId)
      : queryKeys.imports.detail('none'),
    queryFn: () => api.get<ImportStatusResponse>(`/api/imports/${activeJobId}`),
    enabled: step === 3 && activeJobId !== null,
    refetchInterval: query => {
      const status = query.state.data?.status;
      if (status && TERMINAL_STATUSES.has(status)) {
        return false;
      }
      if (realtimeStatus === 'connected') {
        return false;
      }
      return 1000;
    },
  });

  const accounts = useMemo<Account[]>(
    () => accountsQuery.data?.accounts ?? [],
    [accountsQuery.data?.accounts]
  );

  const accountsById = useMemo(() => {
    const map = new Map<string, Account>();
    for (const acc of accounts) {
      map.set(acc.id, acc);
    }
    return map;
  }, [accounts]);

  const effectiveAccountId = accountId || accounts[0]?.id || '';

  const activeJob = jobStatusQuery.data;
  const activeLiveProgress =
    liveProgress && activeJobId && liveProgress.job_id === activeJobId ? liveProgress : null;
  const effectiveJobStatus = activeLiveProgress?.status ?? activeJob?.status ?? 'pending';

  useEffect(() => {
    if (!activeJobId || !TERMINAL_STATUSES.has(effectiveJobStatus)) return;
    if (completedJobsRef.current.has(activeJobId)) return;

    completedJobsRef.current.add(activeJobId);
    void queryClient.invalidateQueries({ queryKey: queryKeys.imports.all() });
    void queryClient.invalidateQueries({ queryKey: queryKeys.transactions.root() });
    if (effectiveJobStatus === 'done') {
      void queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() });
    }
  }, [activeJobId, effectiveJobStatus, queryClient]);

  const previewMutation = useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append('file', file);
      return api.postForm<ImportPreviewResponse>('/api/imports/preview', formData);
    },
    onSuccess: data => {
      const initial = buildInitialMapping(data.suggested_mapping ?? {});
      setPreview(data);
      setMapping(initial.mapping);
      setAmountMode(initial.amountMode);
      setMappingError(null);
      setStep(2);
    },
    onError: error => {
      const message = isApiError(error)
        ? getErrorMessage(error)
        : 'No se pudo analizar el archivo CSV.';
      setFileError(message);
    },
  });

  const createImportMutation = useMutation({
    mutationFn: async (params: {
      file: File;
      targetAccountId: string;
      columnMapping: Record<string, string>;
    }) => {
      const formData = new FormData();
      formData.append('file', params.file);
      formData.append('account_id', params.targetAccountId);
      formData.append('mapping', JSON.stringify(params.columnMapping));
      return api.postForm<ImportCreateResponse>('/api/imports', formData);
    },
    onSuccess: (data, variables) => {
      setLiveProgress(null);
      setActiveJobId(data.import_id);
      setActiveFileName(variables.file.name);
      setStep(3);
      setMappingError(null);
      setToast({
        variant: 'info',
        title: 'Importación iniciada',
        message: 'Estamos procesando las filas de tu archivo CSV.',
      });
      void queryClient.invalidateQueries({ queryKey: queryKeys.imports.all() });
    },
    onError: error => {
      const message = isApiError(error)
        ? getErrorMessage(error)
        : 'No se pudo iniciar la importación.';
      setMappingError(message);
    },
  });

  const columnToField = useMemo(() => {
    const map = new Map<string, keyof ColumnMappingState>();
    const activeFields: Array<keyof ColumnMappingState> =
      amountMode === 'single'
        ? ['date', 'description', 'amount', 'category']
        : ['date', 'description', 'debit', 'credit', 'category'];

    for (const field of activeFields) {
      const col = mapping[field];
      if (col && !map.has(col)) {
        map.set(col, field);
      }
    }
    return map;
  }, [mapping, amountMode]);

  function handleSelectFile(file: File | null) {
    setFileError(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    if (file.size === 0) {
      setSelectedFile(null);
      setFileError('El archivo seleccionado está vacío.');
      return;
    }
    setSelectedFile(file);
  }

  function handleFileInputChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null;
    handleSelectFile(file);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsDragging(false);
    const file = event.dataTransfer.files?.[0] ?? null;
    handleSelectFile(file);
  }

  function handleContinueToPreview() {
    if (!selectedFile) {
      setFileError('Selecciona un archivo CSV para continuar.');
      return;
    }
    setFileError(null);
    previewMutation.mutate(selectedFile);
  }

  function handleMappingFieldChange(field: keyof ColumnMappingState, value: string) {
    setMappingError(null);
    setMapping(prev => ({ ...prev, [field]: value }));
  }

  function handleAmountModeChange(nextMode: AmountMode) {
    setMappingError(null);
    setAmountMode(nextMode);
  }

  function handleConfirmImport() {
    if (!selectedFile || !preview) return;
    const validationError = validateMapping(mapping, amountMode, effectiveAccountId);
    if (validationError) {
      setMappingError(validationError);
      return;
    }
    setMappingError(null);
    createImportMutation.mutate({
      file: selectedFile,
      targetAccountId: effectiveAccountId,
      columnMapping: buildMappingPayload(mapping, amountMode),
    });
  }

  function handleResetWizard() {
    setStep(1);
    setSelectedFile(null);
    setFileError(null);
    setPreview(null);
    setMapping(EMPTY_MAPPING);
    setAmountMode('single');
    setMappingError(null);
    setActiveJobId(null);
    setActiveFileName(null);
    setLiveProgress(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  }

  function handleInspectJob(job: ImportStatusResponse) {
    setLiveProgress(null);
    setActiveJobId(job.id);
    setActiveFileName(extractFilename(job.file_path));
    setStep(3);
  }

  const imports = importsQuery.data ?? [];
  const jobErrors = activeJob ? Object.entries(activeJob.errors) : [];
  const displayMetrics = activeLiveProgress
    ? {
        status: activeLiveProgress.status,
        total: activeLiveProgress.total,
        processed: activeLiveProgress.processed,
        inserted: activeLiveProgress.inserted,
        duplicates: activeLiveProgress.duplicates,
        errorsCount: Math.max(activeLiveProgress.errors_count, jobErrors.length),
      }
    : activeJob
      ? {
          status: activeJob.status,
          total: activeJob.total,
          processed: activeJob.processed,
          inserted: activeJob.inserted,
          duplicates: activeJob.duplicates,
          errorsCount: jobErrors.length,
        }
      : null;
  const progressPercent = getProgressPercent(displayMetrics);
  const activeStatusMeta = getStatusMeta(displayMetrics?.status ?? 'pending');

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark">Importar CSV</h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Importa tus extractos bancarios en tres pasos: archivo, mapeo y seguimiento.
          </p>
        </div>
        {step !== 1 && (
          <Button variant="secondary" onClick={handleResetWizard}>
            Nueva importación
          </Button>
        )}
      </div>

      {/* Stepper */}
      <nav aria-label="Pasos de importación">
        <ol className="grid gap-3 sm:grid-cols-3">
          {WIZARD_STEPS.map(item => {
            const isCurrent = step === item.step;
            const isCompleted = step > item.step;
            return (
              <li
                key={item.step}
                aria-current={isCurrent ? 'step' : undefined}
                className={cn(
                  'flex items-center gap-3 rounded-xl border p-4 transition-colors',
                  isCurrent
                    ? 'border-sky bg-sky-light/15 dark:border-sky-dark-mode dark:bg-sky-dark/15'
                    : isCompleted
                      ? 'border-mint/40 bg-mint-light/10 dark:border-mint-dark/40 dark:bg-mint-dark/10'
                      : 'border-border bg-paper-muted/40 dark:border-border-dark dark:bg-paper-dark/40'
                )}
              >
                <span
                  className={cn(
                    'flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-semibold',
                    isCurrent
                      ? 'bg-sky text-white'
                      : isCompleted
                        ? 'bg-mint text-white'
                        : 'bg-paper text-ink-muted ring-1 ring-border dark:bg-paper-dark dark:text-ink-muted-dark dark:ring-border-dark'
                  )}
                >
                  {isCompleted ? '✓' : item.step}
                </span>
                <div className="min-w-0">
                  <p className="text-sm font-semibold text-ink dark:text-ink-dark">{item.title}</p>
                  <p className="truncate text-xs text-ink-muted dark:text-ink-muted-dark">
                    {item.description}
                  </p>
                </div>
              </li>
            );
          })}
        </ol>
      </nav>

      {/* Wizard Card */}
      <section className="rounded-xl border border-border bg-paper p-6 dark:border-border-dark dark:bg-paper-dark">
        {/* Step 1: Upload file */}
        {step === 1 && (
          <div className="space-y-5">
            <div>
              <h2 className="text-lg font-semibold text-ink dark:text-ink-dark">
                1. Sube tu archivo CSV
              </h2>
              <p className="text-sm text-ink-muted dark:text-ink-muted-dark">
                Detectaremos automáticamente el separador, la codificación y las columnas.
              </p>
            </div>

            <div
              onDragOver={event => {
                event.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={handleDrop}
              className={cn(
                'rounded-xl border-2 border-dashed p-8 text-center transition-colors',
                isDragging || selectedFile
                  ? 'border-sky bg-sky-light/10 dark:border-sky-dark-mode dark:bg-sky-dark/10'
                  : 'border-border hover:border-sky/60 dark:border-border-dark'
              )}
            >
              <input
                ref={fileInputRef}
                id="csv-file-input"
                type="file"
                accept=".csv,text/csv"
                onChange={handleFileInputChange}
                className="sr-only"
                disabled={previewMutation.isPending}
              />

              <svg
                className="mx-auto mb-3 h-10 w-10 text-ink-muted dark:text-ink-muted-dark"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
                aria-hidden="true"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={1.5}
                  d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12"
                />
              </svg>

              {selectedFile ? (
                <div className="space-y-1">
                  <p className="font-medium text-ink dark:text-ink-dark">{selectedFile.name}</p>
                  <p className="text-sm text-ink-muted dark:text-ink-muted-dark">
                    {formatFileSize(selectedFile.size)}
                  </p>
                </div>
              ) : (
                <div className="space-y-1">
                  <p className="font-medium text-ink dark:text-ink-dark">
                    Arrastra tu archivo CSV aquí o selecciónalo desde tu equipo
                  </p>
                  <p className="text-sm text-ink-muted dark:text-ink-muted-dark">
                    Archivo CSV con fila de cabecera (fecha, descripción, importe o cargo/abono).
                  </p>
                </div>
              )}

              <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
                <label
                  htmlFor="csv-file-input"
                  className="inline-flex cursor-pointer items-center justify-center rounded-lg border border-border bg-paper px-4 py-2 text-sm font-medium text-ink transition-colors hover:bg-paper-muted focus-within:ring-2 focus-within:ring-sky dark:border-border-dark dark:bg-paper-dark dark:text-ink-dark dark:hover:bg-paper-muted/10"
                >
                  {selectedFile ? 'Cambiar archivo' : 'Seleccionar archivo CSV'}
                </label>
                {selectedFile && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => {
                      handleSelectFile(null);
                      if (fileInputRef.current) fileInputRef.current.value = '';
                    }}
                    disabled={previewMutation.isPending}
                  >
                    Quitar
                  </Button>
                )}
              </div>
            </div>

            {fileError && (
              <p role="alert" className="text-sm text-coral dark:text-coral-dark-mode">
                {fileError}
              </p>
            )}

            <div className="flex justify-end">
              <Button
                onClick={handleContinueToPreview}
                disabled={!selectedFile || previewMutation.isPending}
                isLoading={previewMutation.isPending}
              >
                {previewMutation.isPending ? 'Analizando archivo...' : 'Continuar a vista previa'}
              </Button>
            </div>
          </div>
        )}

        {/* Step 2: Confirm column mapping on preview */}
        {step === 2 && preview && (
          <div className="space-y-6">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-lg font-semibold text-ink dark:text-ink-dark">
                  2. Confirma el mapeo de columnas
                </h2>
                <p className="text-sm text-ink-muted dark:text-ink-muted-dark">
                  Archivo:{' '}
                  <span className="font-medium text-ink dark:text-ink-dark">
                    {selectedFile?.name}
                  </span>{' '}
                  · {preview.headers.length} columnas · {preview.rows.length} filas en vista previa
                </p>
              </div>
            </div>

            {/* Target account & amount mode */}
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <label
                  htmlFor="import-account"
                  className="mb-1.5 block text-sm font-medium text-ink dark:text-ink-dark"
                >
                  Cuenta destino
                </label>
                {accountsQuery.isLoading ? (
                  <Skeleton variant="text" className="h-10 w-full" />
                ) : accounts.length === 0 ? (
                  <p role="alert" className="text-sm text-coral dark:text-coral-dark-mode">
                    No tienes cuentas activas. Crea una cuenta antes de importar.
                  </p>
                ) : (
                  <select
                    id="import-account"
                    value={effectiveAccountId}
                    onChange={event => {
                      setMappingError(null);
                      setAccountId(event.target.value);
                    }}
                    className={SELECT_CLASS}
                  >
                    {accounts.map(account => (
                      <option key={account.id} value={account.id}>
                        {account.name} ({account.currency})
                      </option>
                    ))}
                  </select>
                )}
              </div>

              <div>
                <span className="mb-1.5 block text-sm font-medium text-ink dark:text-ink-dark">
                  Formato de importes
                </span>
                <div className="flex gap-2" role="radiogroup" aria-label="Formato de importes">
                  <button
                    type="button"
                    role="radio"
                    aria-checked={amountMode === 'single'}
                    onClick={() => handleAmountModeChange('single')}
                    className={cn(
                      'flex-1 rounded-lg border px-3 py-2 text-sm font-medium transition-colors',
                      amountMode === 'single'
                        ? 'border-sky bg-sky-light/20 text-sky dark:border-sky-dark-mode dark:bg-sky-dark/20 dark:text-sky-dark-mode'
                        : 'border-border text-ink-muted hover:text-ink dark:border-border-dark dark:text-ink-muted-dark'
                    )}
                  >
                    Una columna (Importe)
                  </button>
                  <button
                    type="button"
                    role="radio"
                    aria-checked={amountMode === 'split'}
                    onClick={() => handleAmountModeChange('split')}
                    className={cn(
                      'flex-1 rounded-lg border px-3 py-2 text-sm font-medium transition-colors',
                      amountMode === 'split'
                        ? 'border-sky bg-sky-light/20 text-sky dark:border-sky-dark-mode dark:bg-sky-dark/20 dark:text-sky-dark-mode'
                        : 'border-border text-ink-muted hover:text-ink dark:border-border-dark dark:text-ink-muted-dark'
                    )}
                  >
                    Cargo y abono
                  </button>
                </div>
              </div>
            </div>

            {/* Column mapping selectors */}
            <div className="rounded-xl border border-border bg-paper-muted/30 p-4 dark:border-border-dark dark:bg-paper-dark/40">
              <h3 className="mb-3 text-sm font-semibold text-ink dark:text-ink-dark">
                Asignación de columnas
              </h3>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <label
                    htmlFor="map-date"
                    className="mb-1 block text-xs font-medium text-ink-muted dark:text-ink-muted-dark"
                  >
                    Fecha *
                  </label>
                  <select
                    id="map-date"
                    value={mapping.date}
                    onChange={event => handleMappingFieldChange('date', event.target.value)}
                    className={SELECT_CLASS}
                  >
                    <option value="">Sin asignar</option>
                    {preview.headers.map(header => (
                      <option key={header} value={header}>
                        {header}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="map-description"
                    className="mb-1 block text-xs font-medium text-ink-muted dark:text-ink-muted-dark"
                  >
                    Descripción
                  </label>
                  <select
                    id="map-description"
                    value={mapping.description}
                    onChange={event => handleMappingFieldChange('description', event.target.value)}
                    className={SELECT_CLASS}
                  >
                    <option value="">Sin asignar</option>
                    {preview.headers.map(header => (
                      <option key={header} value={header}>
                        {header}
                      </option>
                    ))}
                  </select>
                </div>

                {amountMode === 'single' ? (
                  <div>
                    <label
                      htmlFor="map-amount"
                      className="mb-1 block text-xs font-medium text-ink-muted dark:text-ink-muted-dark"
                    >
                      Importe *
                    </label>
                    <select
                      id="map-amount"
                      value={mapping.amount}
                      onChange={event => handleMappingFieldChange('amount', event.target.value)}
                      className={SELECT_CLASS}
                    >
                      <option value="">Sin asignar</option>
                      {preview.headers.map(header => (
                        <option key={header} value={header}>
                          {header}
                        </option>
                      ))}
                    </select>
                  </div>
                ) : (
                  <>
                    <div>
                      <label
                        htmlFor="map-debit"
                        className="mb-1 block text-xs font-medium text-ink-muted dark:text-ink-muted-dark"
                      >
                        Cargo / Débito *
                      </label>
                      <select
                        id="map-debit"
                        value={mapping.debit}
                        onChange={event => handleMappingFieldChange('debit', event.target.value)}
                        className={SELECT_CLASS}
                      >
                        <option value="">Sin asignar</option>
                        {preview.headers.map(header => (
                          <option key={header} value={header}>
                            {header}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label
                        htmlFor="map-credit"
                        className="mb-1 block text-xs font-medium text-ink-muted dark:text-ink-muted-dark"
                      >
                        Abono / Crédito *
                      </label>
                      <select
                        id="map-credit"
                        value={mapping.credit}
                        onChange={event => handleMappingFieldChange('credit', event.target.value)}
                        className={SELECT_CLASS}
                      >
                        <option value="">Sin asignar</option>
                        {preview.headers.map(header => (
                          <option key={header} value={header}>
                            {header}
                          </option>
                        ))}
                      </select>
                    </div>
                  </>
                )}

                <div>
                  <label
                    htmlFor="map-category"
                    className="mb-1 block text-xs font-medium text-ink-muted dark:text-ink-muted-dark"
                  >
                    Categoría (opcional)
                  </label>
                  <select
                    id="map-category"
                    value={mapping.category}
                    onChange={event => handleMappingFieldChange('category', event.target.value)}
                    className={SELECT_CLASS}
                  >
                    <option value="">Sin asignar</option>
                    {preview.headers.map(header => (
                      <option key={header} value={header}>
                        {header}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            </div>

            {/* Preview table with live mapped-column badges */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-ink dark:text-ink-dark">
                  Vista previa del CSV
                </h3>
                <span className="text-xs text-ink-muted dark:text-ink-muted-dark">
                  Mostrando {Math.min(preview.rows.length, 10)} de {preview.rows.length} filas de
                  muestra
                </span>
              </div>

              <div className="overflow-x-auto rounded-lg border border-border dark:border-border-dark">
                <table className="w-full text-sm">
                  <thead className="bg-paper-muted/50 dark:bg-paper-dark/60">
                    <tr>
                      {preview.headers.map(header => {
                        const mappedField = columnToField.get(header);
                        return (
                          <th
                            key={header}
                            className={cn(
                              'px-3 py-2.5 text-left font-medium text-ink dark:text-ink-dark',
                              mappedField && 'bg-sky-light/15 dark:bg-sky-dark/15'
                            )}
                          >
                            <div className="flex flex-col gap-1">
                              <span>{header}</span>
                              {mappedField ? (
                                <span className="inline-flex w-fit rounded-full bg-sky/15 px-2 py-0.5 text-xs font-medium text-sky dark:bg-sky-dark/30 dark:text-sky-dark-mode">
                                  {FIELD_BADGE_LABELS[mappedField]}
                                </span>
                              ) : (
                                <span className="text-xs font-normal text-ink-muted dark:text-ink-muted-dark">
                                  Ignorada
                                </span>
                              )}
                            </div>
                          </th>
                        );
                      })}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border dark:divide-border-dark">
                    {preview.rows.slice(0, 10).map((row, rowIndex) => (
                      <tr key={rowIndex}>
                        {preview.headers.map((header, colIndex) => {
                          const isMapped = columnToField.has(header);
                          return (
                            <td
                              key={`${rowIndex}-${header}`}
                              className={cn(
                                'whitespace-nowrap px-3 py-2 text-ink dark:text-ink-dark',
                                !isMapped && 'text-ink-muted dark:text-ink-muted-dark'
                              )}
                            >
                              {row[colIndex] || '—'}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                    {preview.rows.length === 0 && (
                      <tr>
                        <td
                          colSpan={preview.headers.length}
                          className="px-3 py-6 text-center text-ink-muted dark:text-ink-muted-dark"
                        >
                          El archivo solo contiene cabeceras y no tiene filas de datos.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {mappingError && (
              <p role="alert" className="text-sm text-coral dark:text-coral-dark-mode">
                {mappingError}
              </p>
            )}

            <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-between">
              <Button
                variant="secondary"
                onClick={() => {
                  setMappingError(null);
                  setStep(1);
                }}
                disabled={createImportMutation.isPending}
              >
                Volver
              </Button>
              <Button
                onClick={handleConfirmImport}
                disabled={createImportMutation.isPending || accounts.length === 0}
                isLoading={createImportMutation.isPending}
              >
                {createImportMutation.isPending
                  ? 'Iniciando importación...'
                  : 'Confirmar e importar'}
              </Button>
            </div>
          </div>
        )}

        {/* Step 3: Live Progress */}
        {step === 3 && (
          <div className="space-y-6">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-lg font-semibold text-ink dark:text-ink-dark">
                  3. Progreso de la importación
                </h2>
                <p className="text-sm text-ink-muted dark:text-ink-muted-dark">
                  {activeFileName ?? extractFilename(activeJob?.file_path ?? null)}
                  {activeJob?.account_id && accountsById.get(activeJob.account_id)
                    ? ` · ${accountsById.get(activeJob.account_id)!.name}`
                    : ''}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {realtimeStatus === 'connected' && (
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-mint-light/60 px-2.5 py-1 text-xs font-medium text-mint dark:bg-mint-dark/20 dark:text-mint-dark-mode">
                    <span className="h-1.5 w-1.5 rounded-full bg-mint" aria-hidden="true" />
                    En vivo
                  </span>
                )}
                {realtimeStatus === 'reconnecting' && (
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-light/60 px-2.5 py-1 text-xs font-medium text-amber dark:bg-amber-dark/20 dark:text-amber-dark-mode">
                    Reconectando...
                  </span>
                )}
                <span
                  className={cn(
                    'inline-flex w-fit items-center rounded-full px-3 py-1 text-xs font-semibold',
                    activeStatusMeta.badgeClass
                  )}
                >
                  {activeStatusMeta.label}
                </span>
              </div>
            </div>

            {jobStatusQuery.isLoading && !displayMetrics ? (
              <div className="space-y-3" aria-busy="true">
                <Skeleton variant="text" className="h-3 w-full" />
                <div className="grid gap-3 sm:grid-cols-4">
                  <Skeleton variant="rectangular" className="h-20" />
                  <Skeleton variant="rectangular" className="h-20" />
                  <Skeleton variant="rectangular" className="h-20" />
                  <Skeleton variant="rectangular" className="h-20" />
                </div>
              </div>
            ) : jobStatusQuery.isError && !displayMetrics ? (
              <div role="alert" className="rounded-lg border border-coral/30 bg-coral-light/10 p-4">
                <p className="text-sm text-coral dark:text-coral-dark-mode">
                  {isApiError(jobStatusQuery.error)
                    ? getErrorMessage(jobStatusQuery.error)
                    : 'No se pudo consultar el estado de la importación.'}
                </p>
              </div>
            ) : (
              displayMetrics && (
                <>
                  {/* Progress Bar */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between text-sm">
                      <span className="text-ink-muted dark:text-ink-muted-dark">
                        {displayMetrics.status === 'done'
                          ? 'Importación finalizada'
                          : displayMetrics.status === 'failed'
                            ? 'La importación terminó con errores'
                            : 'Procesando transacciones...'}
                      </span>
                      <span className="font-mono font-medium text-ink dark:text-ink-dark">
                        {progressPercent}%
                      </span>
                    </div>
                    <div
                      role="progressbar"
                      aria-label="Progreso de la importación"
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={progressPercent}
                      className="h-3 w-full overflow-hidden rounded-full bg-paper-muted dark:bg-paper-dark/80"
                    >
                      <div
                        className={cn(
                          'h-full transition-all duration-300',
                          activeStatusMeta.barClass
                        )}
                        style={{ width: `${progressPercent}%` }}
                      />
                    </div>
                  </div>

                  {/* Counters */}
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="rounded-lg border border-border bg-paper-muted/30 p-4 dark:border-border-dark dark:bg-paper-dark/40">
                      <p className="text-xs font-medium text-ink-muted dark:text-ink-muted-dark">
                        Procesadas
                      </p>
                      <p className="mt-1 font-mono text-2xl font-semibold text-ink dark:text-ink-dark">
                        {displayMetrics.processed} / {displayMetrics.total}
                      </p>
                    </div>
                    <div className="rounded-lg border border-border bg-paper-muted/30 p-4 dark:border-border-dark dark:bg-paper-dark/40">
                      <p className="text-xs font-medium text-ink-muted dark:text-ink-muted-dark">
                        Insertadas
                      </p>
                      <p className="mt-1 font-mono text-2xl font-semibold text-mint dark:text-mint-dark-mode">
                        {displayMetrics.inserted}
                      </p>
                    </div>
                    <div className="rounded-lg border border-border bg-paper-muted/30 p-4 dark:border-border-dark dark:bg-paper-dark/40">
                      <p className="text-xs font-medium text-ink-muted dark:text-ink-muted-dark">
                        Duplicadas
                      </p>
                      <p className="mt-1 font-mono text-2xl font-semibold text-amber dark:text-amber-dark-mode">
                        {displayMetrics.duplicates}
                      </p>
                    </div>
                    <div className="rounded-lg border border-border bg-paper-muted/30 p-4 dark:border-border-dark dark:bg-paper-dark/40">
                      <p className="text-xs font-medium text-ink-muted dark:text-ink-muted-dark">
                        Errores
                      </p>
                      <p className="mt-1 font-mono text-2xl font-semibold text-coral dark:text-coral-dark-mode">
                        {displayMetrics.errorsCount}
                      </p>
                    </div>
                  </div>

                  {/* Row errors */}
                  {jobErrors.length > 0 && (
                    <div className="rounded-lg border border-coral/30 bg-coral-light/10 p-4 dark:border-coral-dark/30 dark:bg-coral-dark/10">
                      <h3 className="mb-2 text-sm font-semibold text-coral dark:text-coral-dark-mode">
                        Detalle de errores ({jobErrors.length})
                      </h3>
                      <ul className="max-h-48 space-y-1 overflow-y-auto text-sm text-ink dark:text-ink-dark">
                        {jobErrors.map(([key, message]) => (
                          <li key={key} className="font-mono text-xs">
                            <span className="font-semibold">{key}:</span> {message}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Step 3 actions */}
                  <div className="flex flex-wrap items-center justify-end gap-3">
                    <a
                      href="/transactions"
                      className="inline-flex items-center justify-center rounded-lg border border-border bg-paper px-4 py-2 text-sm font-medium text-ink transition-colors hover:bg-paper-muted dark:border-border-dark dark:bg-paper-dark dark:text-ink-dark dark:hover:bg-paper-muted/10"
                    >
                      Ver transacciones
                    </a>
                    <Button onClick={handleResetWizard}>Importar otro archivo</Button>
                  </div>
                </>
              )
            )}
          </div>
        )}
      </section>

      {/* Imports History */}
      <section className="space-y-3">
        <h2 className="text-lg font-semibold text-ink dark:text-ink-dark">
          Historial de importaciones
        </h2>

        {importsQuery.isLoading ? (
          <div className="rounded-xl border border-border bg-paper p-5 dark:border-border-dark dark:bg-paper-dark">
            <div className="space-y-3" aria-busy="true">
              <Skeleton variant="text" className="h-10 w-full" />
              <Skeleton variant="text" className="h-10 w-full" />
              <Skeleton variant="text" className="h-10 w-full" />
            </div>
          </div>
        ) : imports.length === 0 ? (
          <EmptyState
            title="No hay importaciones todavía"
            description="Sube un archivo CSV arriba para comenzar a importar tus movimientos."
          />
        ) : (
          <div className="overflow-hidden rounded-xl border border-border bg-paper dark:border-border-dark dark:bg-paper-dark">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-paper-muted/40 dark:bg-paper-dark/60">
                  <tr>
                    <th className="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wider text-ink-muted dark:text-ink-muted-dark">
                      Archivo
                    </th>
                    <th className="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wider text-ink-muted dark:text-ink-muted-dark">
                      Cuenta
                    </th>
                    <th className="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wider text-ink-muted dark:text-ink-muted-dark">
                      Estado
                    </th>
                    <th className="px-4 py-3 text-right text-xs font-semibold uppercase tracking-wider text-ink-muted dark:text-ink-muted-dark">
                      Insertadas / Total
                    </th>
                    <th className="px-4 py-3 text-right text-xs font-semibold uppercase tracking-wider text-ink-muted dark:text-ink-muted-dark">
                      Duplicadas
                    </th>
                    <th className="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wider text-ink-muted dark:text-ink-muted-dark">
                      Fecha
                    </th>
                    <th className="px-4 py-3 text-right text-xs font-semibold uppercase tracking-wider text-ink-muted dark:text-ink-muted-dark">
                      Acciones
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border dark:divide-border-dark">
                  {imports.map(job => {
                    const statusMeta = getStatusMeta(job.status);
                    const accountName = accountsById.get(job.account_id)?.name ?? '—';
                    const errorCount = Object.keys(job.errors).length;
                    return (
                      <tr
                        key={job.id}
                        className="hover:bg-paper-muted/20 dark:hover:bg-paper-dark/40"
                      >
                        <td className="px-4 py-3">
                          <p className="font-medium text-ink dark:text-ink-dark">
                            {extractFilename(job.file_path)}
                          </p>
                          {errorCount > 0 && (
                            <p className="text-xs text-coral dark:text-coral-dark-mode">
                              {errorCount} {errorCount === 1 ? 'error' : 'errores'}
                            </p>
                          )}
                        </td>
                        <td className="px-4 py-3 text-ink dark:text-ink-dark">{accountName}</td>
                        <td className="px-4 py-3">
                          <span
                            className={cn(
                              'inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium',
                              statusMeta.badgeClass
                            )}
                          >
                            {statusMeta.label}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-right font-mono text-ink dark:text-ink-dark">
                          {job.inserted} / {job.total}
                        </td>
                        <td className="px-4 py-3 text-right font-mono text-ink-muted dark:text-ink-muted-dark">
                          {job.duplicates}
                        </td>
                        <td className="px-4 py-3 text-ink-muted dark:text-ink-muted-dark">
                          {formatDateTime(job.created_at)}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <Button variant="ghost" size="sm" onClick={() => handleInspectJob(job)}>
                            Ver progreso
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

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
