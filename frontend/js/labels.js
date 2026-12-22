// Spanish labels for API enum values.
export const CATEGORY = {
  artificial_intelligence: 'Inteligencia Artificial',
  saas: 'SaaS',
  web_development: 'Desarrollo Web',
  cybersecurity: 'Ciberseguridad',
  automation: 'Automatización',
  developer_tools: 'Herramientas de desarrollo',
  education: 'Educación',
  ecommerce: 'E-commerce',
  research: 'Investigación',
  other: 'Otro',
  pending: 'Pendiente',
};

export const STATUS = {
  idea: { label: 'Idea', variant: '' },
  planning: { label: 'Planificación', variant: 'info' },
  in_development: { label: 'En desarrollo', variant: 'accent' },
  testing: { label: 'Testing', variant: 'warning' },
  production: { label: 'Producción', variant: 'success' },
  maintenance: { label: 'Mantenimiento', variant: 'info' },
  archived: { label: 'Archivado', variant: '' },
};

export const PRIORITY = {
  low: { label: 'Baja', variant: '' },
  medium: { label: 'Media', variant: 'info' },
  high: { label: 'Alta', variant: 'warning' },
  critical: { label: 'Crítica', variant: 'danger' },
};

export const TASK_STATUS = { todo: 'Por hacer', in_progress: 'En curso', done: 'Hecha' };

export const ATTENTION = {
  pending_verification: 'Datos pendientes de verificar',
  overdue_tasks: 'Tareas vencidas',
  stale: 'Sin actualizar en 30 días',
  no_repository: 'Sin repositorio vinculado',
};

export const ACTIONS = {
  'project.create': 'Proyecto creado',
  'project.update': 'Proyecto editado',
  'project.status': 'Estado cambiado',
  'project.delete': 'Proyecto eliminado',
  'task.create': 'Tarea creada',
  'task.update': 'Tarea actualizada',
  'task.delete': 'Tarea eliminada',
  'github.connect': 'GitHub conectado',
  'github.disconnect': 'GitHub desconectado',
  'github.import': 'Repositorio importado',
  'github.sync': 'Repositorio sincronizado',
  'repository.link': 'Repositorio vinculado',
  'repository.remove': 'Repositorio quitado',
  'repository.scan': 'Repositorio escaneado',
  'project.apply_scan': 'Stack detectado añadido',
};

// ---------- repository scanner ----------
export const SEVERITY = {
  high: { label: 'Alta', variant: 'danger' },
  medium: { label: 'Media', variant: 'warning' },
  low: { label: 'Baja', variant: 'info' },
};

export const SCAN_KIND = { verified: 'Verificado', suggestion: 'Sugerencia' };

export const FINDING = {
  env_file_committed: { title: 'Hay ficheros .env en el repositorio', detail: 'El escáner no abre su contenido. Comprueba si contienen credenciales reales y, si es así, cámbialas.' },
  key_file_committed: { title: 'Hay ficheros con nombre de clave o certificado', detail: 'Solo se ha comprobado el nombre. Revisa si alguno contiene una clave privada.' },
  docker_root_user: { title: 'La imagen de Docker no define un usuario sin privilegios', detail: 'La etapa final no tiene USER o usa root. Algunas imágenes base ya traen otro usuario, compruébalo.' },
  docker_floating_tag: { title: 'Imagen base de Docker sin versión fija', detail: 'Con «latest» o sin etiqueta, la imagen puede cambiar entre compilaciones.' },
  python_unpinned: { title: 'Dependencias de Python sin versión exacta', detail: 'Sin «==» la instalación puede variar de un día a otro.' },
  node_lockfile_missing: { title: 'package.json sin fichero de bloqueo', detail: 'Sin lockfile, npm, yarn o pnpm pueden instalar versiones distintas en cada equipo.' },
  gitignore_missing: { title: 'No hay .gitignore en la raíz', detail: 'Facilita subir por error secretos o ficheros generados.' },
  readme_missing: { title: 'Añade un README' },
  tests_missing: { title: 'Añade pruebas automáticas', detail: 'No se han encontrado ficheros de test ni frameworks de test conocidos.' },
  ci_missing: { title: 'Añade integración continua', detail: 'No se ha encontrado configuración de los servicios de CI conocidos.' },
  license_missing: { title: 'Añade una licencia', detail: 'Sin licencia, otras personas no tienen permiso para reutilizar el código.' },
  security_policy_missing: { title: 'Añade un SECURITY.md' },
  dependency_updates_missing: { title: 'Activa Dependabot o Renovate', detail: 'Avisan de versiones nuevas de las dependencias.' },
};

export const SCAN_LIMITATION = {
  static_only: 'Análisis estático: el código no se ejecuta y nada se da por probado.',
  no_vulnerability_database: 'Las versiones no se comparan con ninguna base de vulnerabilidades.',
  no_secret_content_scan: 'No se buscan secretos dentro de los ficheros, solo nombres sospechosos.',
  tree_truncated: 'La lista de ficheros está incompleta.',
  files_skipped: 'Algunos manifiestos no se han podido analizar.',
  submodules_not_scanned: 'Los submódulos de Git no se analizan.',
};

export const SCAN_SKIP = {
  too_large: 'demasiado grande', file_limit: 'límite de ficheros por escaneo', total_limit: 'límite de tamaño por escaneo',
  time_limit: 'límite de tiempo', unavailable: 'no disponible en GitHub', binary: 'contenido binario', parse_error: 'formato no válido',
};

export const SECURITY_TOOL = {
  dependabot: 'Dependabot', renovate: 'Renovate', gitleaks: 'Gitleaks', pre_commit: 'pre-commit', codeowners: 'CODEOWNERS',
  snyk: 'Snyk', trivy: 'Trivy', bandit: 'Bandit', codeql: 'CodeQL', dependency_review: 'Dependency Review',
  security_policy: 'Política de seguridad',
};

export const DOC_TYPE = {
  readme: 'README', license: 'Licencia', changelog: 'Cambios', contributing: 'Contribución', architecture: 'Arquitectura',
  security: 'Seguridad', code_of_conduct: 'Conducta', claude: 'Claude Code', agents: 'Agentes', document: 'Documento',
};

export const options = (map, { withEmpty } = {}) => {
  const entries = Object.entries(map).filter(([k]) => k !== 'pending').map(([k, v]) => [k, typeof v === 'string' ? v : v.label]);
  return withEmpty ? [['', withEmpty], ...entries] : entries;
};
