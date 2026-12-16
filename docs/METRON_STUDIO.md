# metron-studio y el ciclo de desarrollo

Herramienta de mantenimiento del conocimiento que sirve Metron CSK. Se ejecuta desde la raíz del
repositorio con el entorno `metron-csk-v2`:

```powershell
conda activate metron-csk-v2
$env:PYTHONPATH = 'src'
python -m metron_csk.studio status
```

| Comando | Qué hace | ¿Escribe en Postgres? |
|---|---|---|
| `status` | Estado del corpus, documentación pendiente, métodos minados y canales | No |
| `docs` | Lista playbooks nuevos o modificados desde la última publicación | No |
| `biblio` | Lista ítems de Zotero con la etiqueta `csk:corpus` que no están en el corpus (requiere Zotero abierto con la API local) | No |
| `distill --budget 2` | Extrae, repara símbolos, audita por ítem y verifica las fuentes pendientes. **Gasta en OpenRouter** | No |
| `mine <carpeta o events.jsonl>` | Mina trazas y guarda en `staging/mining/` los métodos que pasan la puerta de ejecutabilidad | No |
| `publish --release-id <id> [--dry-run]` | Publica literatura verificada + playbooks + métodos minados en el canal `staging` | Sí (nunca en `production`) |

Las carpetas vigiladas y la conexión con Zotero se configuran en `config/studio.yaml`.

## Ciclo típico

1. Editar playbooks, añadir bibliografía o grabar trazas desde camera-calibrations.
2. `docs`, `biblio`, `distill`, `mine` según lo que haya cambiado.
3. `publish --release-id 2026.12.20-dev.1 --dry-run` y, si valida, sin `--dry-run`.
4. Reiniciar el servidor de la API: la release del canal se lee al arrancar.

## Prueba de extremo a extremo

```powershell
python scripts\smoke_e2e.py --app-python F:\anaconda3\envs\camcal\python.exe
```

Graba una traza con el grabador de camera-calibrations, la mina, levanta la API en localhost contra
`staging` y consulta el conocimiento con el cliente y las herramientas `csk_*` de la propia app. No
necesita credenciales ni gasta en modelos.

## Poner en marcha el servidor desplegado

1. Desplegar este código. La migración `007_user_password_hash.sql` debe estar aplicada
   (`metron-studio publish` aplica las migraciones pendientes).
2. Dar contraseña al usuario (se pide por teclado). Sin contraseña, el usuario no puede entrar:

   ```powershell
   python -m metron_csk.api.cli_users --subject <usuario> --display-name "<nombre>" --role admin --client-id camera_calibration-mcp --set-password
   ```

3. Variables del contenedor: `DATABASE_URL`, `METRON_CSK_AUTH_SECRET` y `METRON_CSK_CHANNEL=staging`
   para la fase de experimentación.

## Semántica de la aprobación automática

Ver [ADR 0006](adr/0006-development-auto-approval-and-per-item-publication.md). En resumen: el contenido
aprobado automáticamente se sirve en `staging`, conserva `verification_level: pending_visual_check` y no
se sirve en `production`.
