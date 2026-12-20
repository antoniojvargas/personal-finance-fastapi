# E2E Tests (Playwright)

Suite de pruebas end-to-end con Playwright sobre Chromium contra el stack completo en `docker-compose.e2e.yml`.

## Arranque del entorno E2E

```bash
docker compose -f docker-compose.e2e.yml up -d --build
```

## Ejecución de tests

```bash
cd e2e
npm test
```

En CI (`CI=true`), Playwright ejecuta reintentos automáticos (`retries: 2`) y genera el reporte HTML en `e2e/playwright-report/`.

## Autenticación en tests (`helpers/auth.ts`)

El helper `login(page, email)` autentica al usuario solicitando el magic link desde `/login` y leyendo el enlace real entregado en **Mailpit** (`GET /api/v1/messages` y `GET /api/v1/message/{id}`), en lugar de exponer un endpoint de puerta trasera en el backend.

**Ventaja:** se prueba el flujo real de email de extremo a extremo (generación del token, envío SMTP, plantilla de correo, verificación de un solo uso en `/auth/verify` y emisión de la cookie de sesión `HttpOnly`), sin introducir rutas inseguras exclusivas de test en la API.
