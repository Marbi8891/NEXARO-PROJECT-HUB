import { api } from '../api.js';
import { FINDING, SCAN_KIND, SCAN_LIMITATION, SCAN_SKIP, SECURITY_TOOL, SEVERITY, DOC_TYPE } from '../labels.js';
import { clear, extLink, fmtDate, h, icon, refreshIcons, timeAgo } from '../ui/dom.js';
import { badge, emptyState, errorState, notice, selectEl, skeleton, toast } from '../ui/components.js';

const none = (text = 'No detectado') => h('span', { class: 'faint small' }, text);
const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const card = (title, extra, ...body) => h('section', { class: 'card' },
  h('div', { class: 'card-header' }, h('h2', {}, title), extra), ...body);
const paths = (list) => h('span', { class: 'xs faint path' }, list.join(' · '));

export async function renderRepositoryScan(ctx, repoId) {
  const { container, crumbs, user } = ctx;
  const isOwner = user.role === 'owner';
  container.append(skeleton(2, 'stack'));
  let repo; let scans;
  try {
    [repo, scans] = await Promise.all([api(`/repositories/${repoId}`), api(`/repositories/${repoId}/scans`)]);
  } catch (err) {
    clear(container).append(err.status === 404
      ? h('div', { class: 'card' }, emptyState({ iconName: 'folder-x', title: 'Repositorio no encontrado', action: h('a', { class: 'btn', href: '#/repositories' }, 'Volver a repositorios') }))
      : errorState(err));
    return;
  }
  clear(crumbs).append(h('a', { href: '#/repositories', style: 'color:inherit' }, 'Repositorios'), ' / ', repo.full_name);
  document.title = `Informe de ${repo.full_name} · NEXARO Projects Hub`;

  const actions = h('div', { class: 'row' });
  const body = h('div', { class: 'stack' });
  clear(container).append(
    h('div', { class: 'page-header' },
      h('div', {}, h('h1', {}, 'Informe técnico'),
        h('p', { class: 'muted' }, extLink(repo.html_url, repo.full_name), ' ', repo.private ? badge('Privado', 'outline') : null)),
      actions),
    body);

  const scanBtn = isOwner && h('button', { class: 'btn btn-primary', onclick: scan }, icon('scan-search'), h('span', {}, 'Escanear ahora'));

  async function scan() {
    const label = scanBtn.querySelector('span');
    scanBtn.disabled = true; label.textContent = 'Escaneando…';
    try {
      const created = await api(`/repositories/${repoId}/scans`, { method: 'POST' });
      scans = await api(`/repositories/${repoId}/scans`);
      toast('Escaneo terminado');
      draw(created);
    } catch (err) { toast(err.message, 'error'); } finally { scanBtn.disabled = false; label.textContent = 'Escanear ahora'; }
  }

  async function open(id) {
    clear(body).append(skeleton(2, 'stack'));
    try { draw(await api(`/repositories/${repoId}/scans/${id}`)); } catch (err) { clear(body).append(errorState(err, () => open(id))); }
  }

  function draw(current) {
    clear(actions); clear(body);
    if (scans.length > 1) {
      const history = selectEl(scans.map((s) => [s.id, `${new Date(s.created_at).toLocaleString('es-ES', { dateStyle: 'medium', timeStyle: 'short' })} · ${s.commit_sha.slice(0, 7)}`]),
        current.id, { 'aria-label': 'Escaneos anteriores', style: 'width:auto' });
      history.addEventListener('change', () => open(Number(history.value)));
      actions.append(history);
    }
    if (scanBtn) actions.append(scanBtn);
    if (!current) {
      body.append(h('div', { class: 'card' }, emptyState({
        iconName: 'scan-search', title: 'Este repositorio aún no se ha escaneado',
        text: 'El escáner lee la lista de ficheros y los manifiestos desde GitHub. No descarga el proyecto ni ejecuta su código.',
      })));
    } else body.append(...report(current, repo, isOwner));
    refreshIcons(container);
  }

  if (scans.length) await open(scans[0].id);
  else draw(null);
}

function report(scan, repo, isOwner) {
  const r = scan.report;
  return [
    h('p', { class: 'small muted' }, `Commit ${scan.commit_sha.slice(0, 7)} de ${scan.branch} · ${fmtDate(scan.created_at)} (${timeAgo(scan.created_at)}) · `
      + `${count(r.stats.files, 'fichero', 'ficheros')}, ${r.stats.files_read} leídos`),
    findingsCard(r.findings),
    h('div', { class: 'grid grid-2' }, stackCard(r, scan, repo, isOwner), languagesCard(r.languages)),
    h('div', { class: 'grid grid-2' }, dockerCard(r.docker), qualityCard(r)),
    h('div', { class: 'grid grid-2' }, structureCard(r.structure), docsCard(r.documentation)),
    dependenciesCard(r.dependencies),
    limitsCard(r),
  ];
}

function findingsCard(findings) {
  if (!findings.length) return card('Hallazgos', null, emptyState({ iconName: 'check', title: 'Sin hallazgos', text: 'Ninguna de las comprobaciones del escáner ha encontrado algo que señalar.' }));
  return card('Hallazgos', badge(String(findings.length)), h('ul', { class: 'list' }, findings.map((f) => {
    const text = FINDING[f.code] || { title: f.code };
    const more = f.count > f.evidence.length ? ` y ${f.count - f.evidence.length} más` : '';
    return h('li', {},
      h('div', { class: 'grow' },
        h('div', { class: 'row' }, h('strong', { class: 'small' }, text.title), badge(SEVERITY[f.severity].label, SEVERITY[f.severity].variant), badge(SCAN_KIND[f.kind], 'outline')),
        text.detail && h('p', { class: 'small muted', style: 'margin:4px 0 0' }, text.detail),
        f.evidence.length ? h('div', {}, paths(f.evidence), more && h('span', { class: 'xs faint' }, more)) : null));
  })));
}

function stackCard(r, scan, repo, isOwner) {
  const chips = (items) => (items.length ? h('div', { class: 'row' }, items.map((i) => h('span', { class: 'chip', title: i.evidence.join('\n') }, i.name))) : none());
  const apply = isOwner && repo.project_id && h('button', {
    class: 'btn btn-sm',
    onclick: async () => {
      apply.disabled = true;
      try {
        const a = await api(`/repositories/${repo.id}/scans/${scan.id}/apply`, { method: 'POST' });
        const total = a.languages.length + a.frameworks.length + a.dependencies.length;
        toast(total ? `${count(total, 'elemento añadido', 'elementos añadidos')} al perfil del proyecto` : 'El perfil ya incluía todo lo detectado');
      } catch (err) { toast(err.message, 'error'); } finally { apply.disabled = false; }
    },
  }, icon('plus'), 'Añadir al perfil');
  return card('Stack detectado', apply, h('div', { class: 'card-body stack' },
    h('dl', { class: 'kv' },
      h('dt', {}, 'Frameworks y librerías'), h('dd', {}, chips(r.frameworks)),
      h('dt', {}, 'Gestores de paquetes'), h('dd', {}, chips(r.package_managers))),
    apply && h('p', { class: 'xs faint' }, 'Al añadirlo al perfil no se borra nada. Si el proyecto es público, los lenguajes y frameworks se ven en el portfolio.')));
}

function languagesCard(languages) {
  if (!languages.length) return card('Lenguajes', null, h('div', { class: 'card-body' }, none()));
  return card('Lenguajes', null, h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
    h('caption', { class: 'sr-only' }, 'Lenguajes por tamaño de código'),
    h('thead', {}, h('tr', {}, ['Lenguaje', 'Ficheros', 'Código'].map((t) => h('th', { scope: 'col' }, t)))),
    h('tbody', {}, languages.map((l) => h('tr', {}, h('td', {}, l.name), h('td', {}, String(l.files)), h('td', {}, `${l.percent.toLocaleString('es-ES')} %`)))))));
}

function dockerCard(docker) {
  const files = docker.dockerfiles.map((d) => h('li', {}, h('div', { class: 'grow' },
    h('div', { class: 'small path' }, d.path),
    h('div', { class: 'xs faint path' }, [`Base: ${d.base_images.join(', ')}`, `usuario: ${d.user || 'no indicado'}`,
      d.ports.length && `puertos: ${d.ports.join(', ')}`, d.healthcheck ? 'con healthcheck' : 'sin healthcheck'].filter(Boolean).join(' · ')))));
  const compose = docker.compose.map((c) => h('li', {}, h('div', { class: 'grow' }, h('div', { class: 'small path' }, c.path),
    h('div', { class: 'xs faint path' }, `Servicios: ${c.services.join(', ') || 'ninguno'}`))));
  return card('Docker', null, files.length + compose.length ? h('ul', { class: 'list' }, files, compose) : h('div', { class: 'card-body' }, none('Sin configuración de Docker')));
}

function qualityCard(r) {
  const tools = r.security.tools;
  return card('Calidad y seguridad', null, h('div', { class: 'card-body' }, h('dl', { class: 'kv' },
    h('dt', {}, 'CI/CD'), h('dd', {}, r.ci.length ? r.ci.map((c) => h('div', { class: 'small' }, `${c.provider}${c.name ? `: ${c.name}` : ''} `, paths([c.path]))) : none()),
    h('dt', {}, 'Frameworks de test'), h('dd', {}, r.testing.frameworks.length ? h('div', { class: 'row' }, r.testing.frameworks.map((t) => h('span', { class: 'chip', title: t.evidence.join('\n') }, t.name))) : none()),
    h('dt', {}, 'Ficheros de test'), h('dd', {}, String(r.testing.test_files)),
    h('dt', {}, 'Herramientas de seguridad'), h('dd', {}, tools.length ? h('div', { class: 'row' }, tools.map((t) => h('span', { class: 'chip', title: t.evidence.join('\n') }, SECURITY_TOOL[t.name] || t.name))) : none()))));
}

function structureCard(s) {
  return card('Estructura', null, h('div', { class: 'card-body' }, h('dl', { class: 'kv' },
    h('dt', {}, 'Carpetas principales'), h('dd', {}, s.directories.length ? s.directories.map((d) => h('div', { class: 'small path' }, `${d.name}/ `, h('span', { class: 'xs faint' }, count(d.files, 'fichero', 'ficheros')))) : none('Sin carpetas')),
    h('dt', {}, 'Ficheros en la raíz'), h('dd', {}, s.root_files.length ? paths(s.root_files) : none('Ninguno')))));
}

function docsCard(docs) {
  if (!docs.total) return card('Documentación', null, h('div', { class: 'card-body' }, none()));
  const shown = docs.items.slice(0, 12);
  return card('Documentación', badge(String(docs.total)), h('ul', { class: 'list' }, shown.map((d) => h('li', {},
    h('span', { class: 'grow small path' }, d.path), badge(DOC_TYPE[d.type] || d.type, 'outline'))),
  docs.total > shown.length ? h('li', {}, h('span', { class: 'xs faint' }, `y ${docs.total - shown.length} más`)) : null));
}

function dependenciesCard(deps) {
  if (!deps.items.length) return card('Dependencias', null, h('div', { class: 'card-body' }, none('Sin dependencias declaradas en los manifiestos leídos')));
  const rows = h('tbody', {});
  const search = h('input', { class: 'input', type: 'search', placeholder: 'Filtrar…', 'aria-label': 'Filtrar dependencias', style: 'width:200px' });
  const draw = () => {
    const q = search.value.trim().toLowerCase();
    const items = deps.items.filter((d) => `${d.name} ${d.file}`.toLowerCase().includes(q));
    clear(rows).append(...(items.length ? items.map((d) => h('tr', {},
      h('td', {}, h('span', { class: 'chip' }, d.name)), h('td', { class: 'small' }, d.version === 'url' ? 'Desde URL' : d.version || 'Sin versión'),
      h('td', { class: 'small muted' }, d.scope === 'dev' ? 'Desarrollo' : 'Ejecución'), h('td', { class: 'xs faint path' }, d.file)))
      : [h('tr', {}, h('td', { colspan: '4', class: 'faint small' }, 'Ninguna coincide'))]));
  };
  search.addEventListener('input', draw);
  draw();
  return card(`Dependencias declaradas (${deps.total})`, search,
    h('div', { class: 'table-wrap scan-deps', tabindex: '0', role: 'region', 'aria-label': 'Tabla de dependencias' }, h('table', { class: 'table' },
      h('caption', { class: 'sr-only' }, 'Dependencias declaradas'),
      h('thead', {}, h('tr', {}, ['Paquete', 'Versión', 'Uso', 'Declarada en'].map((t) => h('th', { scope: 'col' }, t)))), rows)),
    deps.total > deps.items.length ? h('p', { class: 'xs faint card-body' }, `Se muestran las primeras ${deps.items.length}.`) : null);
}

function limitsCard(r) {
  return card('Alcance del análisis', null, h('div', { class: 'card-body stack' },
    r.stats.tree_truncated && notice('GitHub no ha devuelto la lista completa de ficheros, así que el informe es parcial y no señala lo que falta.'),
    h('ul', { class: 'small muted', style: 'margin:0;padding-left:18px' }, r.limitations.map((l) => h('li', {}, SCAN_LIMITATION[l] || l))),
    r.skipped.length ? h('details', { class: 'small' }, h('summary', {}, 'Manifiestos que no se han podido analizar'),
      h('ul', { style: 'padding-left:18px' }, r.skipped.map((s) => h('li', { class: 'path' }, `${s.path}: ${SCAN_SKIP[s.reason] || s.reason}`)))) : null));
}
