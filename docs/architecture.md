# Arquitectura del Backend

El paquete `backend/src/finance/` está organizado por capas y módulos de dominio:

```text
backend/src/finance/
├── core/        # Configuración, logging estructurado, errores de dominio y seguridad
├── db/          # Engine async, fábrica de sesiones y Base declarativa de SQLAlchemy
├── modules/     # Módulos de dominio (auth, accounts, transactions, categories, budgets, imports, reports)
│   └── <módulo>/
│       ├── router.py      # Endpoints HTTP / WebSocket
│       ├── schemas.py     # Modelos Pydantic de entrada/salida
│       ├── service.py     # Casos de uso y lógica de negocio
│       ├── repository.py  # Acceso a datos y consultas
│       └── models.py      # Modelos ORM de SQLAlchemy
├── worker/      # Tareas asíncronas en segundo plano
└── main.py      # Punto de entrada de la aplicación FastAPI
```

## Regla de separación de capas

Cada módulo en `modules/` debe respetar estrictamente el flujo **Router → Service → Repository**:

1. **El router conoce HTTP** (`router.py`): recibe peticiones HTTP/WebSocket, valida parámetros y cuerpos con Pydantic (`schemas.py`), resuelve dependencias de FastAPI (`Depends`), traduce excepciones de dominio (`core/errors.py`) a códigos de estado HTTP y devuelve respuestas serializadas. Nunca construye consultas SQL/ORM directamente.
2. **El servicio no conoce HTTP** (`service.py`): implementa la lógica de negocio y coordina las operaciones del caso de uso. No importa tipos de FastAPI/Starlette ni devuelve `HTTPException`, `Request` o `Response`; ante errores de negocio lanza excepciones de dominio propias.
3. **El repositorio es el único que toca SQLAlchemy** (`repository.py` + `models.py`): encapsula todo el acceso a base de datos (consultas, filtros, inserciones y actualizaciones con SQLAlchemy `AsyncSession`). Ni `router.py` ni `service.py` deben construir expresiones `select(...)`, `insert(...)` o manipular `AsyncSession` directamente.
