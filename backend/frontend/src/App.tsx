import './App.css';

function App() {
  return (
    <main className="min-h-screen p-6 md:p-12">
      <div className="max-w-4xl mx-auto space-y-10">
        <header className="text-center space-y-4">
          <h1 className="text-3xl md:text-4xl font-semibold tracking-tight">
            Personal Finance — Design Tokens
          </h1>
          <p className="text-ink-muted max-w-2xl mx-auto">
            Paleta de colores definida con <code>@theme</code> en Tailwind v4. Todos los colores
            semánticos cumplen WCAG AA y <strong>el color nunca es la única señal</strong>.
          </p>
        </header>

        {/* Semantic Colors */}
        <section aria-labelledby="semantic-heading" className="space-y-6">
          <h2 id="semantic-heading" className="text-2xl font-semibold">
            Colores semánticos
          </h2>
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            {[
              {
                name: 'paper',
                label: 'Fondo / Surface',
                light: 'bg-paper text-ink border border-border',
                dark: 'dark:bg-paper-dark dark:text-ink-dark dark:border-border-dark',
                tokens: '--color-paper / --color-paper-dark',
                usage: 'Fondo principal, tarjetas',
              },
              {
                name: 'ink',
                label: 'Texto principal',
                light: 'bg-paper text-ink',
                dark: 'dark:bg-paper-dark dark:text-ink-dark',
                tokens: '--color-ink / --color-ink-dark',
                usage: 'Headings, body text',
              },
              {
                name: 'mint',
                label: 'Ingresos (income)',
                light: 'bg-mint-light text-mint border-mint',
                dark: 'dark:bg-mint-dark/20 dark:text-mint-dark-mode dark:border-mint-dark-mode',
                tokens: '--color-mint / --color-mint-dark-mode',
                usage: 'Importes positivos, + signo, icono ↑',
              },
              {
                name: 'coral',
                label: 'Gastos (expense)',
                light: 'bg-coral-light text-coral border-coral',
                dark: 'dark:bg-coral-dark/20 dark:text-coral-dark-mode dark:border-coral-dark-mode',
                tokens: '--color-coral / --color-coral-dark-mode',
                usage: 'Importes negativos, − signo, icono ↓',
              },
              {
                name: 'amber',
                label: 'Aviso presupuesto',
                light: 'bg-amber-light text-amber border-amber',
                dark: 'dark:bg-amber-dark/20 dark:text-amber-dark-mode dark:border-amber-dark-mode',
                tokens: '--color-amber / --color-amber-dark-mode',
                usage: 'Cerca del límite, icono ⚠, texto',
              },
              {
                name: 'sky',
                label: 'Acento / Acción primaria',
                light: 'bg-sky-light text-sky border-sky',
                dark: 'dark:bg-sky-dark/20 dark:text-sky-dark-mode dark:border-sky-dark-mode',
                tokens: '--color-sky / --color-sky-dark-mode',
                usage: 'Links, botones primarios, focus-ring',
              },
            ].map(color => (
              <article
                key={color.name}
                className={`rounded-xl p-5 border transition-colors ${color.light} ${color.dark}`}
              >
                <div className="flex items-center justify-between mb-3">
                  <span
                    className={`w-8 h-8 rounded-lg ${
                      color.name === 'paper'
                        ? 'bg-paper border border-border'
                        : color.name === 'ink'
                          ? 'bg-ink'
                          : color.name === 'mint'
                            ? 'bg-mint'
                            : color.name === 'coral'
                              ? 'bg-coral'
                              : color.name === 'amber'
                                ? 'bg-amber'
                                : 'bg-sky'
                    }`}
                    aria-hidden="true"
                  />
                  <code className="text-xs text-ink-muted bg-paper-muted px-1.5 py-0.5 rounded">
                    {color.tokens}
                  </code>
                </div>
                <h3 className="font-semibold text-lg mb-1">{color.label}</h3>
                <p className="text-sm text-ink-muted mb-3">{color.usage}</p>
                <div className="flex gap-2 text-sm">
                  <span className={`px-2 py-1 rounded ${color.light} ${color.dark} font-mono`}>
                    Texto
                  </span>
                  <span
                    className={`px-2 py-1 rounded ${color.light} ${color.dark} font-mono bg-paper-muted/50`}
                  >
                    Fondo
                  </span>
                </div>
              </article>
            ))}
          </div>
        </section>

        {/* Redundant Signals Demo */}
        <section aria-labelledby="signals-heading" className="space-y-6">
          <h2 id="signals-heading" className="text-2xl font-semibold">
            Señales redundantes (color + signo + icono + texto)
          </h2>
          <div className="grid gap-4 md:grid-cols-2">
            {/* Income row */}
            <article className="bg-paper-muted/50 rounded-xl p-5 border border-border">
              <h3 className="font-semibold mb-4 flex items-center gap-2 text-ink">
                <span className="text-mint" aria-hidden="true">
                  ▲
                </span>
                Ingreso
              </h3>
              <div className="space-y-3 text-sm">
                <div className="flex items-center gap-3 p-3 bg-mint-light rounded-lg border border-mint">
                  <span className="font-mono text-mint text-lg" aria-label="Importe positivo">
                    +1.250,00 €
                  </span>
                  <span className="text-ink-muted">
                    Signo <code>+</code> + icono ▲ + texto "Ingreso"
                  </span>
                </div>
                <div className="flex items-center gap-3 p-3 bg-sky-light rounded-lg border border-sky">
                  <button className="bg-sky text-white px-4 py-2 rounded-lg font-medium hover:bg-sky-dark focus-ring transition-colors">
                    Nuevo ingreso
                  </button>
                  <span className="text-ink-muted">Botón primario (sky) + focus-ring visible</span>
                </div>
              </div>
            </article>

            {/* Expense row */}
            <article className="bg-paper-muted/50 rounded-xl p-5 border border-border">
              <h3 className="font-semibold mb-4 flex items-center gap-2 text-ink">
                <span className="text-coral" aria-hidden="true">
                  ▼
                </span>
                Gasto
              </h3>
              <div className="space-y-3 text-sm">
                <div className="flex items-center gap-3 p-3 bg-coral-light rounded-lg border border-coral">
                  <span className="font-mono text-coral text-lg" aria-label="Importe negativo">
                    −45,30 €
                  </span>
                  <span className="text-ink-muted">
                    Signo <code>−</code> + icono ▼ + texto "Gasto"
                  </span>
                </div>
                <div className="flex items-center gap-3 p-3 bg-coral-light rounded-lg border border-coral">
                  <span className="px-3 py-1 bg-coral text-white text-xs font-medium rounded">
                    Gasto
                  </span>
                  <span className="text-ink-muted">Badge de categoría + color + texto</span>
                </div>
              </div>
            </article>

            {/* Budget warning */}
            <article className="bg-paper-muted/50 rounded-xl p-5 border border-border md:col-span-2">
              <h3 className="font-semibold mb-4 flex items-center gap-2 text-ink">
                <span className="text-amber" aria-hidden="true">
                  ⚠
                </span>
                Presupuesto: señales de estado
              </h3>
              <div className="grid gap-4 md:grid-cols-3">
                <div className="p-4 bg-mint-light rounded-lg border border-mint">
                  <div className="flex items-center gap-2 mb-2">
                    <span className="text-mint" aria-hidden="true">
                      ✓
                    </span>
                    <span className="font-medium text-mint">En presupuesto</span>
                  </div>
                  <div className="h-2 bg-mint-light rounded-full overflow-hidden">
                    <div className="h-full bg-mint rounded-full" style={{ width: '45%' }} />
                  </div>
                  <p className="text-xs text-ink-muted mt-1">
                    Progreso 45% — verde + check + texto
                  </p>
                </div>
                <div className="p-4 bg-amber-light rounded-lg border border-amber">
                  <div className="flex items-center gap-2 mb-2">
                    <span className="text-amber" aria-hidden="true">
                      ⚠
                    </span>
                    <span className="font-medium text-amber">Cerca del límite</span>
                  </div>
                  <div className="h-2 bg-amber-light rounded-full overflow-hidden">
                    <div className="h-full bg-amber rounded-full" style={{ width: '85%' }} />
                  </div>
                  <p className="text-xs text-ink-muted mt-1">
                    Progreso 85% — ámbar + triángulo + texto
                  </p>
                </div>
                <div className="p-4 bg-coral-light rounded-lg border border-coral">
                  <div className="flex items-center gap-2 mb-2">
                    <span className="text-coral" aria-hidden="true">
                      ✕
                    </span>
                    <span className="font-medium text-coral">Superado</span>
                  </div>
                  <div className="h-2 bg-coral-light rounded-full overflow-hidden">
                    <div className="h-full bg-coral rounded-full" style={{ width: '110%' }} />
                  </div>
                  <p className="text-xs text-ink-muted mt-1">
                    Progreso 110% — coral + cruz + texto
                  </p>
                </div>
              </div>
            </article>
          </div>
        </section>

        {/* Accessibility notes */}
        <section aria-labelledby="a11y-heading" className="space-y-4">
          <h2 id="a11y-heading" className="text-2xl font-semibold">
            Accesibilidad
          </h2>
          <ul className="grid gap-4 md:grid-cols-2 text-sm text-ink-muted">
            <li className="bg-paper-muted/50 p-4 rounded-lg border border-border">
              <strong className="text-ink block mb-1">Contraste WCAG AA</strong>
              Todos los colores semánticos superan 4.5:1 sobre paper (light) y paper-dark (dark).
            </li>
            <li className="bg-paper-muted/50 p-4 rounded-lg border border-border">
              <strong className="text-ink block mb-1">Color ≠ única señal</strong>
              Ingreso/Gasto usan signo (+/−), icono (▲/▼) y texto. Presupuesto usa icono (✓/⚠/✕) y
              texto.
            </li>
            <li className="bg-paper-muted/50 p-4 rounded-lg border border-border">
              <strong className="text-ink block mb-1">Focus visible</strong>
              <code>focus-ring</code> (2px sky) en todos los elementos interactivos.
            </li>
            <li className="bg-paper-muted/50 p-4 rounded-lg border border-border">
              <strong className="text-ink block mb-1">Reduced motion</strong>
              Respeta <code>prefers-reduced-motion</code> desactivando animaciones.
            </li>
            <li className="bg-paper-muted/50 p-4 rounded-lg border border-border">
              <strong className="text-ink block mb-1">Dark mode</strong>
              Paleta completa adaptada vía <code>@media (prefers-color-scheme: dark)</code>.
            </li>
            <li className="bg-paper-muted/50 p-4 rounded-lg border border-border">
              <strong className="text-ink block mb-1">Documentación</strong>
              Ver <code>docs/color-palette.md</code> para tabla completa y clases de utilidad.
            </li>
          </ul>
        </section>
      </div>
    </main>
  );
}

export default App;
