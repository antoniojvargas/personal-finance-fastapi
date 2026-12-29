import js from '@eslint/js'
import globals from 'globals'
import reactPlugin from 'eslint-plugin-react'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import jsxA11y from 'eslint-plugin-jsx-a11y'
import tseslint from 'typescript-eslint'
import eslintConfigPrettier from 'eslint-config-prettier'
import { defineConfig, globalIgnores } from 'eslint/config'

export default defineConfig([
  globalIgnores(['dist', 'node_modules', 'build', '.vite', '*.config.*']),
  {
    files: ['**/*.{ts,tsx}'],
    plugins: {
      react: reactPlugin,
      '@typescript-eslint': tseslint.plugin,
      'react-hooks': reactHooks,
      'react-refresh': reactRefresh,
      'jsx-a11y': jsxA11y,
    },
    languageOptions: {
      globals: {
        ...globals.browser,
        ...globals.es2023,
        HeadersInit: 'readonly',
        BodyInit: 'readonly',
        RequestMode: 'readonly',
        RequestCredentials: 'readonly',
        RequestCache: 'readonly',
        RequestRedirect: 'readonly',
        ReferrerPolicy: 'readonly',
        RequestPriority: 'readonly',
        AbortSignal: 'readonly',
        RequestInit: 'readonly',
      },
      parser: tseslint.parser,
      parserOptions: {
        ecmaFeatures: {
          jsx: true,
        },
        sourceType: 'module',
      },
    },
    settings: {
      react: {
        version: '19',
      },
    },
    rules: {
      // ESLint recommended
      ...js.configs.recommended.rules,
      // TypeScript recommended
      ...tseslint.configs.recommended.rules,
      // React hooks recommended
      ...reactHooks.configs.flat.recommended.rules,
      // React refresh
      ...reactRefresh.configs.vite.rules,
      // JSX a11y recommended
      ...jsxA11y.configs.recommended.rules,
      // Prettier
      ...eslintConfigPrettier.rules,

      // Overrides - disable rules requiring type info
      '@typescript-eslint/no-floating-promises': 'off',
      '@typescript-eslint/no-misused-promises': 'off',
      '@typescript-eslint/no-explicit-any': 'warn',
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
      '@typescript-eslint/consistent-type-imports': 'error',
      'react-hooks/exhaustive-deps': 'warn',
      'react/self-closing-comp': 'error',
      'react/jsx-no-useless-fragment': 'warn',
      'jsx-a11y/anchor-is-valid': 'error',
      'jsx-a11y/click-events-have-key-events': 'warn',
      'jsx-a11y/no-noninteractive-element-interactions': 'warn',
      'jsx-a11y/role-has-required-aria-props': 'warn',
      'no-restricted-syntax': [
        'error',
        {
          selector: "Property[key.name='queryKey'] > ArrayExpression",
          message:
            'Use queryKeys from src/api/keys.ts instead of an array literal in queryKey.',
        },
        {
          selector: "Property[key.name='queryKey'] > ConditionalExpression > ArrayExpression",
          message:
            'Use queryKeys from src/api/keys.ts instead of an array literal in queryKey.',
        },
        {
          selector: "Property[key.name='queryKey'] > LogicalExpression > ArrayExpression",
          message:
            'Use queryKeys from src/api/keys.ts instead of an array literal in queryKey.',
        },
      ],
    },
  },
  {
    // Type-aware linting for API and realtime modules (realtime lives under src/hooks/)
    files: [
      'src/api/**/*.{ts,tsx}',
      'src/realtime/**/*.{ts,tsx}',
      'src/hooks/useRealtime.ts',
      'src/hooks/useLedgerRealtimeSync.ts',
    ],
    ignores: [
      'src/api/types.ts',
      'src/realtime/types.ts',
      '**/__tests__/**',
      '**/__mocks__/**',
      '**/*.test.{ts,tsx}',
    ],
    languageOptions: {
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    rules: {
      '@typescript-eslint/no-floating-promises': 'error',
      '@typescript-eslint/no-misused-promises': 'error',
      '@typescript-eslint/await-thenable': 'error',
      '@typescript-eslint/no-unnecessary-type-assertion': 'error',
      '@typescript-eslint/return-await': ['error', 'in-try-catch'],
    },
  },
])