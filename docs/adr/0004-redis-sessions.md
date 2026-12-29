# ADR 0004: Sesiones revocables en Redis con hash SHA-256 y TTL deslizante

- **Estado:** Aceptado
- **Fecha:** 2026-12-29
- **Referencias:** `backend/src/finance/core/sessions.py`, `backend/src/finance/core/cookies.py`

## Contexto

Los JWT *stateless* dificultan la revocación inmediata (logout real, incidentes de seguridad) y obligan a manejar pares access/refresh token. Guardar el identificador de sesión en texto plano en Redis expondría sesiones activas ante un volcado de memoria o respaldo.

## Decisión

1. **Sesiones en Redis indexadas por hash SHA-256:**
   - La cookie contiene `session_id = secrets.token_hex(32)` (64 caracteres hexadecimales, 256 bits de entropía).
   - Redis guarda los metadatos JSON bajo `session:{sha256(session_id)}`, nunca el identificador en claro.
   - Se mantiene el conjunto `user_sessions:{user_id}` con los hashes activos para permitir revocación masiva por usuario.
2. **TTL deslizante atómico con `GETEX`:**
   - `validate_session()` ejecuta `GETEX key EX <ttl_seconds>` (`SESSION_TTL_DAYS = 30`), leyendo y renovando la expiración en un único viaje de red sin reemitir cookie.
3. **Cookie estandarizada (`core/cookies.py`):**
   - `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age=2592000` y `Secure` fuera de desarrollo.
   - El handshake WebSocket (`/api/ws`) autentica con la misma cookie y valida la cabecera `Origin` frente a `FRONTEND_URL`.

## Consecuencias

- **Positivas:**
  - Logout y revocación de emergencia son inmediatos.
  - Un volcado de lectura de Redis no permite suplantar sesiones.
  - Una sola implementación de sesión cubre REST y WebSocket.
- **Compromiso conocido:**
  - Redis es una dependencia crítica para autenticación y rate limiting (sin fallback en memoria local).
