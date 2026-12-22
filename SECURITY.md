# Seguridad

## Implementado en el MVP

| Área | Medida |
| --- | --- |
| Contraseñas | Argon2id (`argon2-cffi`), mínimo 12 caracteres en el alta |
| Sesiones | Token aleatorio de 256 bits en cookie `HttpOnly`, `SameSite=Lax`, `Secure` configurable; en BD solo se guarda su hash SHA-256; caducan a las 12 h |
| CSRF | Token por sesión enviado en la cabecera `X-CSRF-Token` en toda petición que no sea GET (comparación en tiempo constante) |
| Enumeración de usuarios | Mismo mensaje y mismo coste de hash para usuario inexistente y contraseña errónea |
| Rate limiting | Login/setup: 5 intentos/min por IP. API: 300 peticiones/min por IP |
| Roles | `owner` (escritura) y `viewer` (solo lectura) en el modelo; todas las escrituras exigen `owner` |
| Validación | Pydantic v2 en todas las entradas: longitudes, enums, URLs `http(s)`, formato `owner/repo` |
| Auditoría | Logins (correctos y fallidos), cambios de proyectos, tareas, GitHub y repositorios |
| Token de GitHub | Se valida contra GitHub, se guarda cifrado con Fernet y **nunca** se devuelve al navegador |
| GitHub solo lectura | El cliente únicamente hace GET; un test verifica que no se envía ningún otro método |
| Portfolio | Endpoint aparte con lista blanca de campos; nunca expone notas, seguridad, tareas ni repos privados (tests incluidos) |
| XSS | El frontend inserta datos solo como texto; enlaces filtrados a `http(s)`; CSP `script-src 'self'` sin scripts inline |
| Cabeceras | CSP, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` en la API |
| Secretos | Solo en `.env` (ignorado por git). En producción el backend no arranca con la `NEXARO_SECRET_KEY` por defecto |
| Contenedores | Backend como usuario sin privilegios; backend y BD no publicados al exterior; frontend ligado a `127.0.0.1` |

## Escáner de repositorios

- No ejecuta, importa, clona ni descomprime código de los repositorios. Lee ficheros sueltos con peticiones GET.
- Límites por escaneo: 50 000 ficheros listados, 60 leídos, 256 KB por fichero, 3 MB en total y 40 s de lectura.
- No sigue enlaces simbólicos ni submódulos, y descarta carpetas de terceros como `node_modules`.
- Nunca pide el contenido de `.env` ni de ficheros de claves: solo avisa de que existen.
- Las versiones que son URL se guardan como `url`, porque pueden llevar un token incrustado.
- Los ficheros mal formados se omiten y se indican en el informe.
- No consulta bases de vulnerabilidades ni busca secretos dentro de los ficheros. El informe lo dice.
- Los informes solo son visibles con sesión iniciada; el portfolio público no los expone.

## Recomendaciones de despliegue

- Sirve el Hub detrás de HTTPS (Caddy, Traefik o nginx con Let's Encrypt) y pon `NEXARO_COOKIE_SECURE=true`.
- Usa un token de GitHub *fine-grained* con permisos de solo lectura (Metadata + Contents) y fecha de caducidad.
- Si cambias `NEXARO_SECRET_KEY`, los tokens guardados dejan de poder descifrarse: vuelve a conectar GitHub.
- Haz copias de seguridad del volumen `pgdata` (`docker compose exec db pg_dump ...`).

## Pendiente (fases siguientes)

- Rate limiting compartido (Redis) si se usan varios workers.
- OAuth de GitHub en lugar de token personal.
- Gestión de claves de Claude API / Ollama (fase 7) con el mismo cifrado que el token de GitHub.

## Informar de una vulnerabilidad

Abre un issue privado (Security advisory) en el repositorio o contacta con el propietario directamente.
