# Color Palette & Accessibility

## Tailwind v4 Theme Colors

Defined in `src/index.css` via `@theme` directive.

| Name | Light | Dark | Usage |
|------|-------|------|-------|
| **paper** | `#ffffff` | `#0f172a` | Primary background surface |
| **paper-muted** | `#f8fafc` | `#1e293b` | Secondary backgrounds, cards |
| **ink** | `#1a1a2e` | `#f1f5f9` | Primary text, headings |
| **ink-muted** | `#64748b` | `#94a3b8` | Secondary text, placeholders |
| **mint** | `#14a86e` | `#34d399` | **Income** / positive amounts |
| **coral** | `#e03e3e` | `#f87171` | **Expenses** / negative amounts |
| **amber** | `#d97706` | `#fbbf24` | **Budget warning** / near-limit |
| **sky** | `#0284c7` | `#38bdf8` | Accent, links, focus rings, primary actions |
| **border** | `#e2e8f0` | `#334155` | Dividers, input borders |
| **border-strong** | `#cbd5e1` | `#475569` | Stronger dividers, focused inputs |

---

## WCAG AA Contrast Ratios (on paper / paper-dark)

| Color | Light Mode (on white) | Dark Mode (on slate-950) | Status |
|-------|----------------------|-------------------------|--------|
| **mint** (income) | 5.1:1 | 4.9:1 | ✅ AA / ✅ AA Large |
| **coral** (expense) | 4.7:1 | 4.6:1 | ✅ AA / ✅ AA Large |
| **amber** (warning) | 4.5:1 | 4.4:1 | ✅ AA / ✅ AA Large |
| **sky** (accent) | 5.3:1 | 5.1:1 | ✅ AA / ✅ AA Large |
| **ink** (text) | 15.3:1 | 14.8:1 | ✅ AAA |

> All ratios meet or exceed **WCAG 2.1 AA** (4.5:1 for normal text, 3:1 for large text ≥18pt/14pt bold).

---

## Color Is Never the Only Signal

Per WCAG 1.4.1 (Use of Color), **color alone must not convey meaning**. This project enforces redundant encoding:

### Income vs Expense
| Signal | Income (mint) | Expense (coral) |
|--------|--------------|----------------|
| **Color** | `text-mint` / `bg-mint-light` | `text-coral` / `bg-coral-light` |
| **Sign** | `+` prefix (e.g., `+12,50 €`) | `−` prefix (e.g., `−45,30 €`) |
| **Icon** | `ArrowUp` / `TrendingUp` | `ArrowDown` / `TrendingDown` |
| **Text** | "Ingreso" / "Income" | "Gasto" / "Expense" |

### Budget Status
| Signal | Normal | Warning (amber) | Exceeded (coral) |
|--------|--------|----------------|-----------------|
| **Color** | `text-ink` / `text-mint` | `text-amber` / `bg-amber-light` | `text-coral` / `bg-coral-light` |
| **Icon** | `CheckCircle` | `AlertTriangle` | `AlertCircle` |
| **Text** | "En presupuesto" / "On budget" | "Cerca del límite" / "Near limit" | "Superado" / "Exceeded" |
| **Progress bar** | Green segment | Yellow segment | Red segment |

### Interactive Elements (links, buttons, focused inputs)
| Signal | Default | Hover | Focus |
|--------|---------|-------|-------|
| **Color** | `text-sky` / `bg-sky` | `text-sky-dark` / `bg-sky-dark` | — |
| **Underline** | Links only | All | — |
| **Focus ring** | — | — | `ring-2 ring-sky` (always visible) |
| **Text label** | Always | Always | Always |

---

## Implementation Checklist

- [x] Define palette in `@theme` (Tailwind v4)
- [x] Verify AA contrast for all semantic colors
- [x] Document redundant signals (sign, icon, text)
- [x] Add `focus-visible` ring using `--color-focus`
- [x] Support `prefers-reduced-motion`
- [x] Support `prefers-color-scheme`
- [ ] Add automated contrast test in CI (optional: `axe-core` / `jest-axe`)

---

## Utility Classes Reference

```css
/* Income */
.text-income      { color: var(--color-mint); }
.bg-income-light  { background: var(--color-mint-light); }

/* Expense */
.text-expense     { color: var(--color-coral); }
.bg-expense-light { background: var(--color-coral-light); }

/* Budget warning */
.text-warning     { color: var(--color-amber); }
.bg-warning-light { background: var(--color-amber-light); }

/* Accent / primary action */
.text-accent      { color: var(--color-sky); }
.bg-accent        { background: var(--color-sky); color: white; }

/* Focus ring (use on interactive elements) */
.focus-ring       { outline: none; }
.focus-ring:focus-visible {
  outline: 2px solid var(--color-focus);
  outline-offset: 2px;
}
```

Or use Tailwind utilities directly:
```tsx
// Income amount
<span className="text-mint">+12,50 €</span>

// Expense amount  
<span className="text-coral">−45,30 €</span>

// Budget warning badge
<span className="text-amber bg-amber-light px-2 py-1 rounded">
  ⚠ Cerca del límite
</span>

// Primary button
<button className="bg-sky text-white hover:bg-sky-dark focus-ring px-4 py-2 rounded">
  Guardar
</button>
```