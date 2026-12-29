import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { RouterProvider } from 'react-router';
import { QueryClientProvider } from '@tanstack/react-query';
import { z } from 'zod';
import { queryClient } from './api/queryClient';
import { router } from './routes';
import './index.css';

// Disable Zod's eval-based JIT probe so strict CSP (script-src 'self') stays violation-free.
z.config({ jitless: true });

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>
);
