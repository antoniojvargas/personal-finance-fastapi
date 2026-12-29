# ADR 0003: Autenticación sin contraseñas con verificación de magic link por POST

- **Estado:** Aceptado
- **Fecha:** 2026-12-29
- **Referencias:** `backend/src/finance/modules/auth/`, `backend/frontend/src/features/auth/pages/AuthVerifyPage.tsx`

## Contexto

La autenticación con contraseña introduce riesgos de filtración de credenciales, *credential stuffing* y flujos de recuperación complejos. Por otro lado, verificar un magic link mediante `GET` directo al backend expone los tokens de un solo uso a escáneres de seguridad de correo (Microsoft Defender, Proofpoint, Google), prefetch de clientes de correo y *access logs* del servidor.

## Decisión

1. **Sin contraseñas (`POST /api/auth/magic-link`):**
   - Genera un token aleatorio de 32 bytes (`secrets.token_urlsafe(32)`, 256 bits de entropía).
   - Almacena únicamente `SHA-256(token)` en `login_tokens` con TTL de `15` minutos (`MAGIC_LINK_TTL_MINUTES`, evaluado con el `Clock` inyectable de [ADR 0001](0001-user-timezone-and-injectable-clock.md)).
   - Devuelve siempre la misma respuesta `202 Accepted` exista o no el email (anti-enumeración), protegida con rate limiting en Redis (`5/h` por email y `20/h` por IP).
2. **Verificación por `POST` desde la SPA (`POST /api/auth/verify`):**
   - El correo enlaza al frontend (`{FRONTEND_URL}/auth/verify?token=...`), nunca directamente a la API.
   - La SPA extrae el token y envía `POST /api/auth/verify` con `{ "token": "..." }` en el cuerpo JSON.
   - El backend ejecuta un `UPDATE` atómico: `SET used_at = :now WHERE token_hash = :hash AND used_at IS NULL AND expires_at > :now RETURNING *`. Si no devuelve fila, responde `401`.

## Consecuencias

- **Positivas:**
  - Escáneres de correo, previews y prefetch no consumen el token antes que el usuario.
  - El token no aparece en logs de acceso HTTP del backend ni se filtra vía cabecera `Referer` desde recursos externos.
  - El `UPDATE` atómico impide condiciones de carrera ante dos `POST` simultáneos.
  - Una fuga de base de datos no expone tokens utilizables (solo hashes SHA-256).
- **Compromiso conocido:**
  - Depende de la entregabilidad SMTP y no incluye todavía MFA ni passkeys.
