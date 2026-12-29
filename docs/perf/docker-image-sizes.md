# Backend Docker Image Hardening & Size Notes

## Cambios aplicados

En [`backend/Dockerfile.prod`](../../backend/Dockerfile.prod):

1. **Multi-stage sin `uv` ni compiladores en runtime**:
   - Stage `uv` fijado por versión y digest (`ghcr.io/astral-sh/uv:0.11.16@sha256:440fd6477af86a2f1b38080c539f1672cd22acb1b1a47e321dba5158ab08864d`).
   - Solo se copia `/uv` (no `/uvx`) al stage `builder`, y no se copia ningún binario de `uv` ni compilador (`gcc`, `g++`, `make`, `build-essential`) al stage `runtime`.
   - `UV_NO_CACHE=1` en `builder` para evitar cachés residuales durante la construcción.
   - No se instalan paquetes `apt` en `runtime` (por lo que no se arrastran paquetes recomendados). En [`backend/Dockerfile`](../../backend/Dockerfile) de desarrollo se mantiene `apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*`.
2. **Eliminación de archivos innecesarios en runtime**:
   - Se eliminó `COPY --from=builder /app/src /app/src` (**1.2 MB** medidos en disco), ya que `uv sync --frozen --no-dev --no-editable` instala el paquete `finance` completo en `/app/.venv/lib/python3.12/site-packages/finance` (verificado con `uv build --wheel` que incluye `finance/core/templates/magic_link.html` y `magic_link.txt`).
   - Se eliminaron `ensurepip`, `pip*`, `wheel*`, `/usr/local/bin/pip*`, `/var/lib/apt/lists/*`, `/var/cache/apt/*` y `/tmp/*` del Python base en una sola capa `RUN` junto con la creación de `appuser` (UID/GID `10001`) y `/data/uploads`.
   - Se conserva `UV_COMPILE_BYTECODE=1` en `builder` para evitar recompilar `.pyc` en arranque y mantener compatibilidad con un eventual sistema de archivos de solo lectura.
3. **Verificación automática en CI**:
   - El job `build-prod-images` de [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) ahora reporta `docker images` y `size_bytes` de `finance-backend:prod` y `finance-frontend:prod`, y falla si aparecen `uv`, `uvx`, `gcc`, `g++`, `cc`, `make`, `pip` o `pip3` en `finance-backend:prod`.

## Imágenes base fijadas por digest (índice multi-arch)

| Archivo | Imagen | Digest |
| --- | --- | --- |
| `backend/Dockerfile.prod`, `backend/Dockerfile` | `ghcr.io/astral-sh/uv:0.11.16` | `sha256:440fd6477af86a2f1b38080c539f1672cd22acb1b1a47e321dba5158ab08864d` |
| `backend/Dockerfile.prod`, `backend/Dockerfile` | `python:3.12-slim` | `sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76` |
| `backend/frontend/Dockerfile.prod`, `backend/frontend/Dockerfile` | `node:22-alpine` | `sha256:83d923b3c7447fd998cbada9d918d67f64efc7375a104f4ce681f0e8cd496400` |
| `backend/frontend/Dockerfile.prod` | `nginxinc/nginx-unprivileged:1.27-alpine` | `sha256:65e3e85dbaed8ba248841d9d58a899b6197106c23cb0ff1a132b7bfe0547e4c0` |
| `docker-compose.prod.yml` | `postgres:16-alpine` | `sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93` |
| `docker-compose.prod.yml` | `redis:7-alpine` | `sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe` |

## Tamaño antes y después (`finance-backend:prod`)

> [!NOTE]
> El daemon de Docker local (OrbStack) no estaba en ejecución en esta sesión, por lo que no se registran estimaciones inventadas. Los valores exactos deben completarse tras ejecutar el job `Build production images` en CI o localmente con los comandos de abajo.

| Variante | Tamaño (`docker image inspect .Size`) | Notas |
| --- | --- | --- |
| Antes (`main` @ `f720135`) | _pendiente de medir con Docker/CI_ | Incluía `/app/src` duplicado (1.2 MB en disco), `ensurepip`/`pip`/`wheel` del Python base y capas separadas de `mkdir`/`chown`. |
| Después (`chore/docker-hardening`) | _pendiente de medir en `build-prod-images`_ | Sin `/app/src` duplicado, sin `ensurepip`/`pip`/`wheel`, sin `uv`/compiladores en runtime y con capas `RUN` consolidadas. |

### Cómo reproducir la medición localmente

```bash
# Antes (desde main)
git show main:backend/Dockerfile.prod > /tmp/Dockerfile.prod.before
docker build -f /tmp/Dockerfile.prod.before -t finance-backend:before backend
docker image inspect finance-backend:before --format '{{.Size}}'

# Después (rama actual)
docker build -f backend/Dockerfile.prod -t finance-backend:after backend
docker image inspect finance-backend:after --format '{{.Size}}'

# Comparación legible
docker images --format "{{.Repository}}:{{.Tag}}\t{{.Size}}" finance-backend:before
docker images --format "{{.Repository}}:{{.Tag}}\t{{.Size}}" finance-backend:after
```
