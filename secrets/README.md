# Secrets

Este directorio contiene secretos en tiempo de ejecución para la pila de **producción**.

## Estructura esperada

```
secrets/
├── postgres_password    # Contraseña de la base de datos PostgreSQL
├── database_url         # URL completa de conexión a la BD (con contraseña)
├── secret_key           # Clave secreta de la app (mín. 32 caracteres)
└── smtp_password        # Contraseña del servidor SMTP para envío de emails
```

## Uso

- En desarrollo: **no uses este directorio**. Las variables se toman de `.env` (ver `.env.example`).
- En producción: Docker Compose monta estos archivos como **Docker secrets** y la app los lee vía las variables `*_FILE` (ej. `DATABASE_URL_FILE=/run/secrets/database_url`).

## Seguridad

- **Nunca** subas secretos reales a este repositorio.
- Este directorio está en `.gitignore`.
- En CI/producción, inyecta los secretos desde el gestor de secretos de tu plataforma (GitHub Environments, AWS Secrets Manager, 1Password CLI, etc.).
- Los archivos deben tener permisos `600` y ser propiedad del usuario que ejecuta los contenedores.