import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import { queryKeys } from '../api/keys';

interface Import {
  id: string;
  filename: string;
  status: 'pending' | 'processing' | 'completed' | 'failed';
  total_rows: number;
  imported_rows: number;
  failed_rows: number;
  account_id: string;
  account?: { name: string };
  created_at: string;
  completed_at?: string;
}

interface ImportPreview {
  headers: string[];
  rows: Record<string, string>[];
  detected_mapping: Record<string, string>;
  suggested_account?: string;
}

/**
 * Imports Page - CSV import functionality.
 */
export default function ImportsPage() {
  const queryClient = useQueryClient();
  const [showUpload, setShowUpload] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [uploading, setUploading] = useState(false);

  const { data: imports, isLoading } = useQuery({
    queryKey: queryKeys.imports.all(),
    queryFn: async () => {
      const response = await api.get('/api/imports');
      return response as Import[];
    },
    staleTime: 30_000,
  });

  const previewMutation = useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append('file', file);
      const response = await fetch('/api/imports/preview', {
        method: 'POST',
        body: formData,
        credentials: 'include',
      });
      if (!response.ok) throw new Error('Error al previsualizar');
      return response.json() as Promise<ImportPreview>;
    },
    onSuccess: (data) => setPreview(data),
    onError: (err) => alert(err instanceof Error ? err.message : 'Error al previsualizar'),
    onSettled: () => setPreviewing(false),
  });

  const importMutation = useMutation({
    mutationFn: async ({ file, mapping, account_id }: { file: File; mapping: Record<string, string>; account_id: string }) => {
      const formData = new FormData();
      formData.append('file', file);
      formData.append('mapping', JSON.stringify(mapping));
      formData.append('account_id', account_id);
      const response = await fetch('/api/imports', {
        method: 'POST',
        body: formData,
        credentials: 'include',
      });
      if (!response.ok) throw new Error('Error al importar');
      return response.json();
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.imports.all() });
      setShowUpload(false);
      setSelectedFile(null);
      setPreview(null);
    },
    onError: (err) => alert(err instanceof Error ? err.message : 'Error al importar'),
    onSettled: () => setUploading(false),
  });

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (file) {
      setSelectedFile(file);
      setPreview(null);
    }
  }

  async function handlePreview() {
    if (!selectedFile) return;
    setPreviewing(true);
    previewMutation.mutate(selectedFile);
  }

  function handleConfirmImport() {
    if (!selectedFile || !preview) return;
    setUploading(true);
    importMutation.mutate({
      file: selectedFile,
      mapping: preview.detected_mapping,
      account_id: preview.suggested_account || '',
    });
  }

  function formatDate(dateStr: string): string {
    return new Date(dateStr).toLocaleDateString('es-ES', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  function getStatusBadge(status: string) {
    const styles: Record<string, { bg: string; text: string; label: string }> = {
      pending: { bg: 'bg-amber-light dark:bg-amber-dark/20', text: 'text-amber dark:text-amber-dark-mode', label: 'Pendiente' },
      processing: { bg: 'bg-sky-light dark:bg-sky-dark/20', text: 'text-sky dark:text-sky-dark-mode', label: 'Procesando' },
      completed: { bg: 'bg-mint-light dark:bg-mint-dark/20', text: 'text-mint dark:text-mint-dark-mode', label: 'Completado' },
      failed: { bg: 'bg-coral-light dark:bg-coral-dark/20', text: 'text-coral dark:text-coral-dark-mode', label: 'Fallido' },
    };
    return styles[status] || styles.pending;
  }

  if (isLoading) {
    return (
      <div className="space-y-6" aria-busy="true">
        <div className="flex items-center justify-between">
          <div className="h-8 w-48 bg-ink-muted/20 rounded animate-pulse" />
        </div>
        <div className="bg-paper-muted/50 rounded-xl p-5 border border-border dark:border-border-dark animate-pulse">
          <div className="h-4 w-3/4 bg-ink-muted/20 rounded mb-4" />
          <div className="space-y-3">
            {[1, 2, 3].map((i) => (
              <div key={i} className="h-12 bg-ink-muted/20 rounded" />
            ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink dark:text-ink-dark">Importar CSV</h1>
          <p className="text-ink-muted dark:text-ink-muted-dark">
            Sube tus extractos bancarios en formato CSV
          </p>
        </div>
        <button
          onClick={() => setShowUpload(true)}
          className="inline-flex items-center gap-2 bg-sky text-white px-4 py-2 rounded-lg font-medium hover:bg-sky-dark"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
          </svg>
          Subir archivo
        </button>
      </div>

      {/* Upload Modal */}
      {showUpload && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50" onClick={() => { setShowUpload(false); setSelectedFile(null); setPreview(null); }}>
          <div className="bg-paper dark:bg-paper-dark rounded-xl p-6 w-full max-w-2xl max-h-[90vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between mb-6">
              <h2 className="text-xl font-semibold text-ink dark:text-ink-dark">Nueva importación</h2>
              <button onClick={() => { setShowUpload(false); setSelectedFile(null); setPreview(null); }} className="p-2 text-ink-muted hover:text-ink">
                <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>

            {!preview ? (
              // Step 1: File selection
              <div className="space-y-4">
                <div
                  className={`border-2 border-dashed rounded-xl p-8 text-center transition-colors ${
                    selectedFile ? 'border-sky bg-sky-light/10 dark:bg-sky-dark/10' : 'border-border dark:border-border-dark hover:border-sky/50'
                  }`}
                  onClick={() => document.getElementById('csv-file')?.click()}
                >
                  <input
                    id="csv-file"
                    type="file"
                    accept=".csv"
                    onChange={handleFileChange}
                    className="hidden"
                    disabled={previewing}
                  />
                  <svg className="w-12 h-12 mx-auto mb-4 text-ink-muted" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                  </svg>
                  <p className="text-ink dark:text-ink-dark mb-1">
                    {selectedFile ? selectedFile.name : 'Arrastra tu archivo CSV aquí o haz clic para seleccionar'}
                  </p>
                  <p className="text-sm text-ink-muted dark:text-ink-muted-dark">
                    Formato: CSV con cabecera. Columnas típicas: fecha, descripción, importe, categoría.
                  </p>
                </div>

                {selectedFile && (
                  <button
                    onClick={handlePreview}
                    disabled={previewing}
                    className="w-full bg-sky text-white py-3 rounded-lg font-medium hover:bg-sky-dark disabled:opacity-50"
                  >
                    {previewing ? 'Analizando...' : 'Previsualizar e importar'}
                  </button>
                )}
              </div>
            ) : (
              // Step 2: Preview
              <div className="space-y-4">
                <div className="bg-sky-light/10 dark:bg-sky-dark/10 rounded-lg p-4 border border-sky/20 dark:border-sky-dark/20">
                  <h3 className="font-semibold text-sky dark:text-sky-dark-mode mb-2">Previsualización</h3>
                  <p className="text-sm text-ink-muted dark:text-ink-muted-dark">
                    Se detectaron <strong>{preview.rows.length}</strong> filas con <strong>{preview.headers.length}</strong> columnas.
                  </p>
                </div>

                <div className="overflow-x-auto max-h-64">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="bg-paper-muted/50 dark:bg-paper-dark/50">
                        {preview.headers.map((h) => (
                          <th key={h} className="px-3 py-2 text-left font-medium text-ink dark:text-ink-dark">{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {preview.rows.slice(0, 5).map((row, i) => (
                        <tr key={i} className="border-t border-border dark:border-border-dark">
                          {preview.headers.map((h) => (
                            <td key={h} className="px-3 py-2 text-ink dark:text-ink-dark">{row[h] || '—'}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {preview.rows.length > 5 && (
                  <p className="text-sm text-ink-muted dark:text-ink-muted-dark text-center">
                    ... y {preview.rows.length - 5} filas más
                  </p>
                )}

                <div className="bg-amber-light/10 dark:bg-amber-dark/10 rounded-lg p-4 border border-amber/20 dark:border-amber-dark/20">
                  <h4 className="font-semibold text-amber dark:text-amber-dark-mode mb-2">Mapeo detectado</h4>
                  <dl className="grid gap-2 sm:grid-cols-2 text-sm">
                    {Object.entries(preview.detected_mapping).map(([csvField, appField]) => (
                      <div key={csvField}>
                        <dt className="text-ink-muted dark:text-ink-muted-dark">{csvField}</dt>
                        <dd className="font-medium text-ink dark:text-ink-dark">{appField}</dd>
                      </div>
                    ))}
                  </dl>
                </div>

                <div className="flex gap-3 pt-4">
                  <button
                    onClick={() => { setPreview(null); setSelectedFile(null); }}
                    className="flex-1 px-4 py-2.5 rounded-lg border border-border dark:border-border-dark text-ink dark:text-ink-dark hover:bg-paper-muted/50"
                  >
                    Cambiar archivo
                  </button>
                  <button
                    onClick={handleConfirmImport}
                    disabled={uploading}
                    className="flex-1 px-4 py-2.5 rounded-lg bg-sky text-white hover:bg-sky-dark disabled:opacity-50"
                  >
                    {uploading ? 'Importando...' : 'Confirmar importación'}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Imports History */}
      <div className="bg-paper-muted/50 rounded-xl border border-border dark:border-border-dark overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full" role="grid">
            <thead className="bg-paper-muted/30 dark:bg-paper-dark/30">
              <tr>
                <th className="px-4 py-3 text-left text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Archivo</th>
                <th className="px-4 py-3 text-left text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Cuenta</th>
                <th className="px-4 py-3 text-left text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Estado</th>
                <th className="px-4 py-3 text-right text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Filas</th>
                <th className="px-4 py-3 text-left text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Fecha</th>
                <th className="px-4 py-3 text-right text-xs font-semibold text-ink-muted dark:text-ink-muted-dark uppercase tracking-wider">Acciones</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border dark:divide-border-dark">
              {imports?.map((imp) => {
                const status = getStatusBadge(imp.status);
                return (
                  <tr key={imp.id} className="hover:bg-paper-muted/30 dark:hover:bg-paper-dark/30">
                    <td className="px-4 py-3">
                      <p className="font-medium text-ink dark:text-ink-dark">{imp.filename}</p>
                      <p className="text-xs text-ink-muted dark:text-ink-muted-dark">{imp.total_rows} filas totales</p>
                    </td>
                    <td className="px-4 py-3 text-ink dark:text-ink-dark">{imp.account?.name || '—'}</td>
                    <td className="px-4 py-3">
                      <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium ${status.bg} ${status.text}`}>
                        {status.label}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-sm text-ink dark:text-ink-dark">
                      {imp.imported_rows} / {imp.total_rows}
                    </td>
                    <td className="px-4 py-3 text-ink dark:text-ink-dark">{formatDate(imp.created_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <button className="text-sm text-sky hover:underline">Ver</button>
                    </td>
                  </tr>
                );
              })}
              {(!imports || imports.length === 0) && (
                <tr>
                  <td colSpan={6} className="px-4 py-12 text-center text-ink-muted dark:text-ink-muted-dark">
                    <p className="mb-2">No hay importaciones aún</p>
                    <button onClick={() => setShowUpload(true)} className="text-sky hover:underline">
                      Subir tu primer archivo
                    </button>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}