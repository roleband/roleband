### eager: the shell imports this file, so every message in it ships in the shell
### (docs/copy.md section 3). The compiler numbers its messages first.

## Navegación
shell-nav-radar = Radar
shell-nav-top-picks = Destacados
shell-nav-pipeline = Seguimiento
shell-nav-profile = Perfil
shell-nav-insights = Análisis
shell-nav-companies = Empresas
shell-nav-duplicates = Duplicados
shell-nav-notifications = Notificaciones
shell-nav-settings = Ajustes
shell-nav-features = Funciones
shell-nav-theme = Claro y oscuro

## Pestañas de Análisis
shell-tab-insights-overview = Resumen
shell-tab-insights-hiring = Contratación
shell-tab-insights-pace = Ritmo
shell-tab-insights-pay = Compensación
shell-tab-insights-stock = Acciones
shell-tab-insights-skills = Habilidades
shell-tab-insights-pipeline = Seguimiento

## Pestañas de Ajustes
shell-tab-settings-companies = Empresas que sigues
shell-tab-settings-ai = IA
shell-tab-settings-schedule = Programación
shell-tab-settings-recipes = Recetas
shell-tab-settings-retention = Conservación de datos

## Pestañas de Perfil
shell-tab-profile-looking-for = Qué buscas
shell-tab-profile-experience = Tu experiencia
shell-tab-settings-preferences = Preferencias

## La barra superior
shell-route-welcome = Bienvenida
shell-route-compare = Comparar
shell-route-dashboard = RoleBand
shell-route-passed-over = Descartados
shell-skip-to-content = Saltar al contenido
shell-topbar-aria = Barra superior
shell-breadcrumb-aria = Ruta de navegación
shell-palette-open-aria = Abrir la paleta de comandos, ⌘ K
shell-palette-open-title = Paleta de comandos (⌘K)
shell-stats-aria = Resumen del radar
shell-stat-unknown = Desconocido
shell-stat-new = nuevos
shell-stat-new-aria = { $count } nuevos en los últimos 2 días
shell-stat-new-title = Mostrar los puestos publicados en los últimos 2 días
shell-stat-reposted = republicados
shell-stat-reposted-aria = { $count } republicados hoy
shell-stat-reposted-title = Mostrar los puestos republicados hoy
shell-stat-lens-clear-title = Mostrar todos los puestos
shell-loading-page = Cargando esta página…
shell-load-page-failed = No se pudo cargar esta página
shell-loading-role = Cargando este puesto…
shell-load-role-failed = No se pudo cargar este puesto

## La barra lateral
shell-rail-aria = Principal
shell-brand = RoleBand
shell-brand-line = Radar de oportunidades
shell-rail-collapse-aria = Contraer la navegación
shell-rail-expand-aria = Expandir la navegación
shell-rail-collapse = Contraer
shell-rail-expand = Expandir
shell-theme-aria = Cambiar el tema
shell-theme-title = Tema
shell-theme-light = Modo claro
shell-theme-dark = Modo oscuro

## Actualidad de los datos
shell-freshness-label = Último escaneo
shell-freshness-offline = Último escaneo desconocido
shell-freshness-offline-aria = Último escaneo: desconocido
shell-freshness-offline-title = Estado no disponible
shell-freshness-oldest = Escaneo más antiguo: { $when }
shell-freshness-never = Aún sin escanear
shell-freshness-market = { $scan ->
    [paused] Mercado amplio en pausa
   *[running] Mercado amplio { $percent } %
}
shell-freshness-market-title = { $scan ->
    [paused] Primer escaneo del mercado amplio: { $checked } de { $total } empresas leídas, { $hiring } contratan para ti. Se reanuda cuando conectes el cargador
   *[running] Primer escaneo del mercado amplio: { $checked } de { $total } empresas leídas, { $hiring } contratan para ti
}
shell-freshness-waiting = Esperando un escaneo completo: { $companies }
shell-reason-setup-source = Ejecuta ./setup.sh en tu carpeta de código fuente para terminar la actualización. El escaneo se reanuda justo después.
shell-freshness-aria = Último escaneo: { $state }
shell-freshness-loading-aria = Último escaneo: cargando

## El botón de escaneo
shell-scan-result-new = +{ $count } nuevos
shell-scan-result-none = Al día
shell-scan-queued-until = { $count } en cola · esperando hasta las { $time }
shell-scan-queued-blocked = { $count } en cola · { $reason ->
    [paused] en pausa
    [policy_denied] escaneo desactivado
    [backoff] un sitio pidió bajar el ritmo
   *[other] en espera
}
shell-scan-queued = { $count } en cola
shell-scan-waiting = { $count } en cola · { $reason ->
    [preflight_running] comprobando primero esta versión
    [preflight_failed] en espera: esta versión no pasó sus comprobaciones
    [waiting_for_wake] esperando a que tu equipo se reactive
    [waiting_for_mains] esperando a que tu equipo se conecte a la corriente
    [schema_pending] esperando a que termine una actualización
    [dependencies_pending] esperando a que termine una actualización
    [setup_source] ejecuta ./setup.sh para terminar la actualización
    [supervisor_stale] el servicio en segundo plano no está en marcha
    [busy_external] hay otro escaneo en marcha
   *[other] esperando
}
shell-scan-stopping = Deteniendo…
shell-scan-stop = Detener el escaneo
shell-scan-scanning = Escaneando…
shell-scan-queued-label = En cola
shell-scan-now = Escanear ahora
shell-scan-stop-queued-aria = Detener el escaneo en cola
shell-scan-in-progress-aria = Escaneo en curso
shell-scan-queued-aria = Escaneo en cola
shell-scan-stopped = Detenido
shell-scan-could-not-start = No se pudo iniciar
shell-scan-could-not-stop = No se pudo detener
shell-scan-stop-title = Detener el escaneo
shell-scan-running-title = Buscando puestos nuevos en todas las empresas que sigues…
shell-scan-requested-title = Esperando para empezar
shell-scan-idle-title = Buscar puestos nuevos en todas las empresas que sigues
shell-scan-company-count = { $count ->
    [one] { $count } empresa
    [many] { $count } de empresas
   *[other] { $count } empresas
}
shell-scan-found = { $count } encontrados
shell-scan-choose-aria = Elegir las empresas que escanear
shell-scan-some-title = Escanear algunas empresas
shell-scan-add-title = Añadir empresas a este escaneo

## La paleta de comandos
shell-palette-navigate = Ir a
shell-palette-actions = Acciones
shell-palette-subtab = { $section }: { $tab }
shell-palette-theme-light = Cambiar al tema claro
shell-palette-theme-dark = Cambiar al tema oscuro
shell-palette-shortcuts = Atajos de teclado
shell-palette-compare = { $count ->
    [one] Comparar { $count } puesto
    [many] Comparar { $count } de puestos
   *[other] Comparar { $count } puestos
}
shell-palette-clear-compare = Vaciar la comparación ({ $count })
shell-palette-search = Buscar puestos con “{ $query }”
shell-palette-aria = Paleta de comandos
shell-palette-placeholder = Busca puestos o ve a cualquier sitio…
shell-palette-query-aria = Consulta de comandos
shell-palette-list-aria = Comandos
shell-palette-empty = Ningún comando coincide
shell-palette-capture = Capturar
shell-palette-capture-step = Añadir un siguiente paso
shell-palette-capture-comment = Añadir un comentario
shell-palette-capture-save = Guardar un puesto
shell-capture-load-failed = No se pudo abrir la captura rápida.

## La campana de notificaciones y sus categorías
shell-notif-digest = Puestos nuevos para ti
shell-notif-reminder = Recordatorio
shell-notif-saved-listed = Puesto guardado publicado
shell-notif-pay-up = El rango publicado subió
shell-notif-pay-down = El rango publicado bajó
shell-notif-reposted = Puesto guardado republicado
shell-notif-long-open = Puesto guardado abierto hace tiempo actualizado
shell-notif-changed = Puesto guardado modificado
shell-notif-closed = Puesto guardado cerrado
shell-notif-scanning = Escaneando
shell-notif-scan-problems = El escaneo terminó con problemas
shell-notif-scan-unfinished = El escaneo se quedó sin tiempo
shell-notif-scan-failed = El escaneo falló
shell-notif-coverage = Problema de cobertura en una empresa que sigues
shell-notif-scan-stopped = Escaneo detenido
shell-notif-top-pick = Nuevo destacado
shell-notif-picks-stalled = Revisiones retrasadas
shell-notif-steps-failing = Una parte de tu radar no se actualiza
shell-notif-other = Notificación
shell-notif-mark-read-failed = No se pudo marcar como leída. Inténtalo de nuevo.
shell-bell-aria-count = Notificaciones, { $badge }
shell-bell-unread = { $count } sin leer
shell-bell-row-unread = no leída
shell-bell-empty = Aún no hay notificaciones.
shell-bell-load-failed = No se pudieron cargar las notificaciones. Inténtalo de nuevo.
shell-bell-view-all = Ver todas

## Comparar en la barra superior
shell-compare-chip = en comparación
shell-compare-chip-aria = { $count ->
    [one] { $count } puesto en comparación
    [many] { $count } de puestos en comparación
   *[other] { $count } puestos en comparación
}
shell-compare-chip-title = Abrir la comparación
shell-compare-save-failed = No se pudo conservar tu selección para comparar. Puede perderse al recargar.
shell-compare-cleared = { $count ->
    [one] Se quitó { $count } puesto de la comparación
    [many] Se quitaron { $count } de puestos de la comparación
   *[other] Se quitaron { $count } puestos de la comparación
}
shell-rail-picks-unseen = con novedades
shell-rail-item-count = { $label }, { $badge }
shell-rail-features-new = función nueva
shell-arrange-hint = Pulsa la flecha arriba o abajo para moverlo.
shell-arrange-moved = { $name }, { $index } de { $count }

## La paleta de comandos: pistas de teclado
shell-palette-hint-navigate = navegar
shell-palette-hint-select = seleccionar
shell-palette-hint-close = cerrar
shell-model-switch = { $phase ->
    [downloading] descargando modelo
   *[converting] cambiando modelo
}
shell-model-switch-aria = { $phase ->
    [downloading] Descargando el modelo de clasificación. Abre Ajustes › IA para ver su progreso
   *[converting] Cambiando el modelo de clasificación. Abre Ajustes › IA para ver su progreso
}
shell-model-switch-title = Consulta su progreso en Ajustes › IA. La clasificación sigue funcionando mientras tanto.
shell-tab-settings-plugins = Plugins
shell-tab-settings-privacy = Privacidad
shell-freshness-checked = Último escaneo · { $age }
shell-scan-updating-estimates = Actualizando estimaciones…
shell-scan-updating-estimates-aria = Actualizando estimaciones

shell-tab-insights-levels = Niveles

shell-tab-pipeline-list = En consideración

shell-tab-pipeline-board = Tablero

shell-tab-pipeline-up-next = Lo próximo

shell-tab-pipeline-week = Semana
