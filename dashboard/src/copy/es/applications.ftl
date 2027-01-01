applications-board-load-failed = No se pudo cargar tu seguimiento

applications-board-scroll-back = Mostrar columnas anteriores

applications-board-scroll-on = Mostrar columnas siguientes

applications-column-decided = Decididos

applications-column-closed = Rechazados o cerrados

applications-column-count-of = { $count } de { $total }

applications-no-matches = Nada coincide con estos filtros.

applications-empty = Aún no hay nada en tu seguimiento

applications-empty-hint = Guarda un { -role(num: "one") } de tu radar para añadirlo aquí.

applications-empty-radar = Abrir Radar

applications-column-menu = Opciones de la columna { $column }

applications-column-hide = Ocultar columna

applications-column-hide-last = Siempre queda una columna en el tablero

applications-search-label = Buscar candidaturas por { -company(num: "one") } o título

applications-search-placeholder = Buscar { -company(num: "one") } o título…

applications-filter-highlight-instead = Resaltar en su lugar

applications-filter-reset = Restablecer todo

applications-filter-remove = Quitar el filtro { $filter }

applications-filter-menu = Filtrar candidaturas

applications-filter-quick = Filtros rápidos

applications-quick-overdue = Con retraso

applications-quick-due-week = Próximos 7 días

applications-quick-needs-next = Necesita un siguiente paso

applications-quick-quiet = Sin noticias

applications-quick-stalled = Estancada

applications-quick-high-priority = Prioridad alta

applications-filter-while = Al filtrar

applications-mode-only = Mostrar solo coincidencias

applications-mode-only-hint = Lo que no coincide se oculta.

applications-mode-highlight = Resaltar coincidencias

applications-mode-highlight-hint = Todo sigue visible y lo que no coincide se atenúa.

applications-columns = Columnas

applications-columns-hidden = { $count ->
        [one] Columnas, { $count } oculta
        [many] Columnas, { $count } ocultas
       *[other] Columnas, { $count } ocultas
    }

applications-columns-show = Mostrar columnas

applications-columns-show-all = Mostrar todas las columnas

applications-card-actions = Mover o cambiar { $title }

applications-card-due-interview = { $offset ->
        [0] Entrevista hoy
        [1] Entrevista mañana
       *[other] Entrevista el { $date }
    }

applications-card-due-step = { $offset ->
        [0] Vence hoy
        [1] Vence mañana
       *[other] Vence el { $date }
    }

applications-card-overdue = { $days ->
        [one] { $days } día de retraso
        [many] { $days } de días de retraso
       *[other] { $days } días de retraso
    }

applications-card-last-contact = Último contacto: { $date }

applications-card-last-touched = Último cambio: { $date }

applications-card-day-time = { $day }, { $time }

applications-card-ask-outcome = ¿Cómo te fue?

applications-card-age = { $days } d

applications-card-when-detail = { $when } · { $detail }

applications-card-step-spoken = Siguiente paso: { $step }, { $when }

applications-card-round-spoken = Entrevista: { $label }, { $when }

applications-card-round-ask-spoken = Entrevista: { $label }, { $day }. ¿Cómo te fue?

applications-card-posting-closed = Oferta cerrada
applications-card-posting-moved = Trasladada
applications-card-posting-maybe-moved = Quizá trasladada

applications-card-priority = Prioridad: { $level }

applications-priority-none = Sin prioridad

applications-priority-urgent = Urgente

applications-priority-high = Alta

applications-priority-medium = Media

applications-priority-low = Baja

applications-priority-menu = Prioridad de { $title }



applications-card-ended = { $ending } en la etapa { $stage }

applications-menu-label = Mover { $title }

applications-menu-move-to = Mover a

applications-menu-remove = Quitar del seguimiento

applications-moved = Se movió { $title } a { $stage }

applications-moved-hidden = Se movió { $title } a { $stage }. La columna { $column } está oculta.

applications-move-undo = Deshacer

applications-move-failed = No se pudo mover { $title }. Inténtalo de nuevo.

applications-undo-failed = No se pudo devolver { $title } a donde estaba. Inténtalo de nuevo.


applications-removed = Se quitó { $title } de tu seguimiento

applications-remove-failed = No se pudo quitar { $title }. Inténtalo de nuevo.

applications-interview-title = ¿Cuándo es la entrevista?

applications-interview-for = { $title } en { $company }


applications-interview-when-timed = { $date } · { $time }

applications-interview-when-day = { $date } · aún sin hora

applications-interview-zone = Zona horaria: { $zone }

applications-interview-no-time = Aún sin hora

applications-interview-times = Horas

applications-interview-time-invalid = Escribe una hora como { $example }.

applications-interview-day-missing = Elige el día de la entrevista.

applications-interview-optional = Opcional

applications-interview-round-recruiter = Preselección

applications-interview-round-hiring-manager = Responsable de contratación

applications-interview-round-technical = Técnica

applications-interview-round-panel = Panel

applications-interview-round-final = Ronda final

applications-interview-round = Ronda

applications-interview-round-add = Añadir otra ronda

applications-interview-round-name = Nombre de la ronda

applications-interview-default-label = Entrevista

applications-interview-time = Hora

applications-interview-format = Formato

applications-interview-format-video = Videollamada

applications-interview-format-phone = Teléfono

applications-interview-format-onsite = Presencial

applications-interview-link = Enlace de la reunión

applications-interview-link-placeholder = Pega el enlace de la reunión

applications-interview-link-invalid = Pega el enlace completo, empezando por https://.

applications-interview-cancel = Cancelar

applications-interview-submit = Mover a { $stage }

applications-interview-add-title = Añadir entrevista

applications-interview-edit-title = Editar entrevista

applications-interview-edit-submit = Guardar entrevista

applications-interview-delete = Eliminar entrevista

applications-interview-outcome = Resultado

applications-interview-outcome-none = Aún no

applications-interview-outcome-passed = Superada

applications-interview-outcome-not-passed = No superada

applications-interview-outcome-cancelled = Cancelada

applications-interview-prompt-people = Con quién hablarás
applications-interview-prompt-questions = Preguntas que hacer
applications-interview-prompt-points = Puntos que transmitir
applications-ws-round-prepare = Con quién hablarás, preguntas que hacer, puntos que transmitir
applications-interview-notes = Notas

applications-interview-failed = No se pudo guardar la entrevista. Inténtalo de nuevo.
applications-interview-calendar = Añadir al calendario
applications-interview-calendar-label = Añadir { $label } a tu calendario
applications-interview-calendar-title = { $label } con { $company }
applications-ws-layout-failed = No se pudo guardar la disposición del espacio de trabajo. Inténtalo de nuevo.

applications-interview-delete-failed = No se pudo eliminar la entrevista. Inténtalo de nuevo.

applications-interview-delete-confirm = ¿Eliminar esta entrevista?
applications-round-no-date = Aún sin día
applications-ws-interviews-past = Anteriores: { $count }
applications-round-prep = Preparación de { $label }
applications-round-prep-tick = Preparado: { $item }
applications-prep-skill = Tu trabajo con { $skill }
applications-prep-pay = Banda de compensación: { $band }
applications-prep-company = Infórmate sobre { $company }

applications-tabs-label = Vistas del seguimiento

applications-list-head-next = Siguiente paso

applications-list-head-actions = Acciones

applications-list-clear = Nada pendiente de empezar

applications-list-clear-board = Ver en el Tablero los puestos en curso

applications-list-hidden = Oculto · { $title }

applications-list-column-left = Mover a la izquierda

applications-list-column-right = Mover a la derecha

applications-list-columns-reset = Restablecer columnas

applications-upnext-overdue = Con retraso

applications-upnext-day = { $offset ->
        [0] Hoy
        [1] Mañana
       *[other] { $date }
    }

applications-upnext-interview = Entrevista: { $label }

applications-upnext-step = Siguiente paso: { $step }

applications-upnext-step-when = Antes del final del día

applications-upnext-empty = No hay nada pendiente. Fija un siguiente paso o añade una entrevista a una candidatura y aparecerá aquí.

applications-upnext-all-day = Todo el día

applications-upnext-done-label = Marcar como hecho: { $step }

applications-upnext-done = Hecho · { $step }

applications-upnext-outcome = Entrevistas pasadas

applications-upnext-outcome-label = Resultado de { $label }

applications-upnext-outcome-set = { $label }: { $outcome }

applications-upnext-undo-failed = No se pudo deshacer ese cambio en { $title }. Inténtalo de nuevo.

applications-month-label = Calendario

applications-month-prev = Mes anterior

applications-month-next = Mes siguiente

applications-month-today = Hoy

applications-month-interviews = { $count ->
    [one] { $count } entrevista
    [many] { $count } de entrevistas
   *[other] { $count } entrevistas
}

applications-month-steps = { $count ->
    [one] { $count } siguiente paso
    [many] { $count } de siguientes pasos
   *[other] { $count } siguientes pasos
}

applications-month-day = { $date }: { $summary }

applications-month-legend-interview = Entrevista

applications-month-legend-step = Siguiente paso

applications-month-day-empty = No hay nada este día.

applications-month-failed = No se pudo cargar el calendario















applications-stage-menu-label = Cambiar la etapa de { $title }
applications-stage-star = { $stage }: cambiar la etapa

applications-change-failed = No se pudo guardar ese cambio en { $title }. Inténtalo de nuevo.
applications-cv-changed = El CV para { $title } ha cambiado. Revísalo antes de marcarlo como hecho.

applications-posting-closed = La oferta cerró { $ago }.

applications-posting-closed-undated = La oferta está cerrada.
applications-posting-moved = Esta oferta pasó a la nueva página de empleo de la empresa.
applications-posting-moved-unsure = Es posible que esta oferta haya pasado a la nueva página de empleo de la empresa.
applications-open-moved = Abrir la oferta nueva

applications-crossing-reopened = { $days ->
    [0] La oferta se republicó el mismo día que enviaste tu candidatura.
    [one] La oferta se republicó { $days } día después de enviar tu candidatura.
    [many] La oferta se republicó { $days } de días después de enviar tu candidatura.
   *[other] La oferta se republicó { $days } días después de enviar tu candidatura.
}

applications-crossing-pay = { $days ->
    [0] El rango publicado cambió el mismo día que enviaste tu candidatura.
    [one] El rango publicado cambió { $days } día después de enviar tu candidatura.
    [many] El rango publicado cambió { $days } de días después de enviar tu candidatura.
   *[other] El rango publicado cambió { $days } días después de enviar tu candidatura.
}

applications-crossing-dismiss = Descartar


applications-next-interview-none = No tienes ninguna entrevista programada.

applications-next-interview-all-day = { $date }, todo el día

applications-next-interview-at = { $date }, { $time }

applications-next-interview-meta = { $when } · { $format }

applications-next-interview-join = Unirse

applications-next-interview-join-label = Unirse a { $label }









applications-next-save = Guardar paso

applications-notes-title = Notas




applications-notes-label = Notas










applications-feed-added = Añadido a tu seguimiento

applications-feed-added-at = Añadido en la etapa { $stage }

applications-feed-moved = Movido a { $stage }
applications-feed-undone = Se deshizo el movimiento a { $stage }
applications-feed-removed = Quitado de tu seguimiento en la etapa { $stage }
applications-feed-returned = De vuelta en tu seguimiento
applications-feed-restored = De vuelta en tu seguimiento en la etapa { $stage }

applications-feed-priority = Prioridad cambiada

applications-feed-notes = Notas editadas

applications-feed-next-step = Siguiente paso cambiado
# kind=status note="A recorded change: a next step was added; $step is the step, as the person wrote it"
applications-feed-step-added = Siguiente paso añadido: { $step }
# kind=status note="A recorded change: a next step's words or day changed; $step is the step after the change"
applications-feed-step-edited = Siguiente paso cambiado: { $step }
# kind=status note="A recorded change: a next step was ticked done; $step is the step"
applications-feed-step-done = Hecho: { $step }
# kind=status note="A recorded change: a next step ticked done was opened again; $step is the step"
applications-feed-step-reopened = Siguiente paso abierto de nuevo: { $step }
# kind=status note="A recorded change: a next step was removed; $step is the step"
applications-feed-step-removed = Siguiente paso quitado: { $step }
applications-feed-cv-added = CV añadido: { $file }
applications-feed-cv-sent = CV marcado como enviado: { $file }
applications-feed-cv-unsent = CV marcado como no enviado: { $file }
applications-feed-cv-discarded = CV descartado: { $file }
applications-feed-cv-replaced = CV sustituido: { $file }
applications-feed-cv-drafted = CV redactado: { $file }
applications-feed-cv-chosen = CV elegido: { $file }
applications-feed-cv-unchosen = CV de nuevo por revisar: { $file }
applications-feed-letter-added = Carta de presentación añadida: { $file }
applications-feed-letter-replaced = Carta de presentación sustituida: { $file }
applications-feed-letter-sent = Carta de presentación marcada como enviada: { $file }
applications-feed-letter-unsent = Carta de presentación marcada como no enviada: { $file }
applications-feed-letter-discarded = Carta de presentación descartada: { $file }

applications-feed-updated = Actualizado


applications-feed-jump-label = Ir a

applications-feed-jump-month = { $month }, ir a otro momento

applications-feed-jump-recent = Lo más reciente

applications-feed-jump-applied = Cuando te postulaste

applications-feed-jump-interview = Primera entrevista

applications-feed-jump-offer = La oferta

applications-feed-jump-beginning = El principio

applications-feed-jump-comments = { $count ->
    [one] 1 comentario
    [many] { $count } de comentarios
   *[other] { $count } comentarios
}

applications-comment-label = Comentario



applications-comment-author-you = Tú

applications-comment-author-agent = App de asistente

applications-comment-edited = Editado

applications-comment-edit = Editar comentario

applications-comment-delete-label = Eliminar comentario

applications-comment-delete-confirm = ¿Eliminar este comentario?

applications-comment-delete = Eliminar

applications-comment-save = Guardar

applications-comment-failed = No se pudo guardar tu comentario. Inténtalo de nuevo.

applications-comment-delete-failed = No se pudo eliminar ese comentario. Inténtalo de nuevo.


applications-facts-posting = Oferta

applications-facts-interviews = Entrevistas

applications-fact-priority = Prioridad

applications-fact-days = En esta etapa

applications-fact-days-value = { $days ->
    [one] { $days } día
    [many] { $days } de días
   *[other] { $days } días
}



applications-fact-starred = Guardado



applications-fact-last-activity = Última actividad




applications-fact-pay = Rango publicado

applications-fact-pay-none = No publicado


applications-fact-level = Nivel





applications-read-posting = Ver la oferta

applications-interview-add = Añadir entrevista

applications-interview-edit-label = Editar { $label }

applications-posting-row = Seguimiento

applications-posting-stage = Etapa

applications-posting-since-today = Desde hoy

applications-posting-ended = Terminó

applications-posting-interview = Entrevista

applications-posting-next-step = Siguiente paso


applications-posting-due = Vence

applications-posting-due-day = { $offset ->
        [0] Hoy
        [1] Mañana
       *[other] { $date }
    }

applications-posting-history-title = Historial de seguimiento

applications-posting-history-interview = Entrevista: { $label }













applications-ws-load-failed = No se pudo cargar el espacio de trabajo

applications-ws-next = Siguientes pasos



applications-ws-next-add = Añadir un siguiente paso

applications-ws-next-edit = Editar el siguiente paso: { $step }

applications-ws-next-due = Vence

applications-ws-next-due-none = Aún sin día

applications-ws-next-due-clear = Quitar el día
# kind=button note="In a next step's edit, takes the step off the list with nothing kept, for one added by mistake"
applications-ws-next-remove = Quitar
applications-ws-next-done-fold = Hechos: { $count }
applications-ws-next-delete-label = Eliminar el paso: { $step }
applications-ws-next-delete-confirm = ¿Eliminar este paso?
applications-ws-next-delete = Eliminar

applications-ws-notes-hint = Escribe lo que sabes y a quién conociste. Escribe / para títulos, listas y listas de tareas.
applications-notes-too-long = Sin guardar: { $over } caracteres por encima del límite.
applications-notes-pictures-left-out = { $count ->
        [one] La imagen no se guardó: las notas guardan texto y enlaces.
        [many] { $count } de imágenes no se guardaron: las notas guardan texto y enlaces.
       *[other] { $count } imágenes no se guardaron: las notas guardan texto y enlaces.
    }
applications-notes-picture = Imagen
applications-notes-merged = Estas notas también se cambiaron en otro lugar. Se guardan ambas versiones.
applications-notes-versions = Versiones anteriores
applications-notes-versions-loading = Leyendo las versiones anteriores…
applications-notes-versions-none = Ninguna todavía. Se guarda una versión cada vez que vuelves a escribir.
applications-notes-versions-failed = No se pudieron leer las versiones anteriores. Inténtalo de nuevo.
applications-notes-version-put-back = Restaurar
applications-notes-version-put-back-label = Restaurar la versión del { $when }
applications-notes-version-back = Se restauró la versión del { $when }. Deshacer devuelve la página como estaba.
applications-notes-blocks = Bloques
applications-notes-block-text = Texto
applications-notes-block-heading = Título { $level }
applications-notes-block-bullets = Lista con viñetas
applications-notes-block-numbers = Lista numerada
applications-notes-block-checklist = Lista de tareas
applications-notes-block-quote = Cita
applications-notes-block-divider = Separador
applications-notes-block-none = Ningún bloque con ese nombre.
applications-notes-help = Ayuda de formato
applications-notes-help-title = Formato
applications-notes-help-lines = Empieza una línea con
applications-notes-help-words = Estilo del texto
applications-notes-style-bold = Negrita
applications-notes-style-italic = Cursiva
applications-notes-style-strike = Tachado
applications-notes-style-code = Código
applications-notes-help-slash = O escribe / y elige un bloque por su nombre.
applications-notes-help-links = Selecciona palabras y pulsa { $link }, o pega un enlace sobre ellas, para enlazarlas. Mantén { $key } y haz clic en un enlace para abrirlo.
applications-notes-key-ctrl = Ctrl
applications-notes-key-shift = Mayús
applications-notes-help-select = O selecciona palabras y elige un estilo en la barra que aparece sobre ellas.
applications-notes-bar = Dar estilo a la selección
applications-notes-turn-into = Convertir en
applications-notes-turn-into-label = Convertir en, ahora { $block }
applications-notes-style-tip = { $name } ({ $keys })
applications-notes-link = Enlace
applications-notes-link-field = Dirección del enlace
applications-notes-link-placeholder = Pega un enlace
applications-notes-link-remove = Quitar enlace
applications-notes-link-invalid = Usa una dirección web o de correo.
applications-notes-check = { $checked ->
    [yes] Hecho: { $line }
   *[no] Pendiente: { $line }
}

applications-ws-ask-outcome = ¿Cómo te fue?

applications-feed-title = Actividad
applications-feed-empty = Aún no hay comentarios ni cambios.
applications-feed-load-failed = No se pudo cargar la actividad
applications-feed-fold = { $count ->
    [one] { $count } actualización
    [many] { $count } de actualizaciones
   *[other] { $count } actualizaciones
}
applications-comment-placeholder = Escribe lo que pasó
applications-comment-submit = Comentar

## El paso Adapta tu CV y el CV guardado con un puesto, bajo Seguimiento en la columna lateral
applications-step-tailor-cv = Adapta tu CV
applications-step-review-cv = Revisa tu CV
applications-documents-title = CV y carta de presentación
applications-cv-name = CV
applications-letter-name = Carta de presentación
applications-cv-add = Añade un CV que hiciste
applications-cv-empty = Suelta aquí tu CV
applications-cv-drop = Suelta para añadirlo
applications-cv-open = Abrir el CV
applications-cv-draft = Borrador del CV
applications-cv-draft-waits = Pendiente de que lo revises
applications-cv-draft-open = Abrir el borrador del CV
applications-cv-use = Usar este CV
applications-cv-use-confirm = { $since ->
        [yes] Tu CV para este puesto ahora es { $file }. ¿Usar este en su lugar? Ese se elimina. Una copia de seguridad puede conservarlo.
       *[no] ¿Usar este en lugar de { $file }? Ese se elimina. Una copia de seguridad puede conservarlo.
    }
applications-cv-use-failed = No se pudo usar este CV. Inténtalo de nuevo.
applications-cv-ask-changes = Pedir cambios
applications-cv-changes-say = { $adds ->
        [no] Dile a tu asistente qué cambiar. No puede añadir archivos aquí, así que te da el CV para que lo añadas tú.
       *[yes] Dile a tu asistente qué cambiar. El nuevo borrador sustituye a este.
    }
applications-cv-changes-sentence = Usa el comando roleband para cambiar el borrador de mi CV para el puesto { $id }: «{ $title }» en { $company }.
applications-cv-turn = Te toca
applications-cv-back = Volver al chat
applications-cv-back-say = Sigue en el chat que tenías o en uno nuevo. Tu asistente encuentra sus notas sobre este puesto.
applications-cv-back-sentence = Usa el comando roleband para seguir con mi CV para el puesto { $id }: «{ $title }» en { $company }.
applications-cv-strong = Fuerte
applications-cv-thin = Flojo
applications-cv-missing = Falta
applications-cv-line = página { $page }, { $place }
applications-cv-line-page = página { $page }
applications-cv-page = { $number }
applications-cv-fit = Encaje con este puesto
applications-cv-score-said = Encaje de { $score } sobre 100
applications-cv-usual-scored = Tu CV de siempre obtuvo { $score }
applications-cv-usual = Tu CV de siempre
applications-cv-no-score = Aún sin puntuación
applications-cv-ask-notes = Pídelo en el chat.
applications-cv-no-notes = Tu asistente no dejó notas sobre este CV.
applications-cv-earlier = Estas notas son del borrador anterior a este.
applications-cv-not-checked = Las líneas de arriba no se pudieron comprobar en este archivo.
applications-cv-draft-soon = El borrador vuelve aquí
applications-cv-read = Leerlo
applications-cv-download = Descargar
applications-cv-download-label = Descargar el CV
applications-cv-ready = Listo para enviar
applications-documents-mark-sent = { $held ->
        [cv] Marcar CV enviado
        [letter] Marcar carta enviada
       *[both] Marcar ambos enviados
    }
applications-cv-mark-sent-undo = Deshacer
applications-cv-discard-label = Descartar el CV
applications-cv-discard-confirm = ¿Descartar este CV? Una copia de seguridad puede conservarlo.
applications-cv-discard = Descartar
applications-cv-close = Cerrar el CV
applications-cv-no-preview = Este tipo de archivo se abre en la app con la que se hizo. Descárgalo para leerlo.
applications-cv-read-failed = No se pudo abrir el CV
applications-cv-download-failed = No se pudo descargar el CV. Inténtalo de nuevo.
applications-cv-add-failed = No se pudo añadir el CV. Inténtalo de nuevo.
applications-cv-discard-failed = No se pudo descartar el CV. Inténtalo de nuevo.
applications-cv-sent-failed = No se pudo marcar el CV como enviado. Inténtalo de nuevo.
applications-cv-unsent-failed = No se pudo deshacer. Inténtalo de nuevo.
applications-letter-add = Añade una carta de presentación que escribiste
applications-letter-empty = Suelta aquí tu carta
applications-letter-open = Abrir la carta de presentación
applications-letter-download-label = Descargar la carta de presentación
applications-letter-discard-label = Descartar la carta de presentación
applications-letter-discard-confirm = ¿Descartar esta carta de presentación? Una copia de seguridad puede conservarla.
applications-letter-close = Cerrar la carta de presentación
applications-letter-read-failed = No se pudo abrir la carta de presentación
applications-letter-download-failed = No se pudo descargar la carta de presentación. Inténtalo de nuevo.
applications-letter-add-failed = No se pudo añadir la carta de presentación. Inténtalo de nuevo.
applications-letter-discard-failed = No se pudo descartar la carta de presentación. Inténtalo de nuevo.
applications-document-replace = Sustituir
applications-documents-new-version = Versión nueva
applications-documents-sent = Enviado
applications-documents-last-sent = Último envío
applications-documents-history-title = Historial de documentos
applications-history-day = { $offset ->
        [0] Hoy
        [1] Ayer
       *[other] { $date }
    }
applications-documents-history-sent = { $held ->
        [cv] Enviado: { $cv }
        [letter] Enviada: { $letter }
       *[both] Enviados: { $cv } y { $letter }
    }
applications-documents-history-letter = carta
applications-documents-history-ready = Por enviar: { $file }
applications-documents-history-review = Por revisar: { $file }
applications-posting-then = Oferta
applications-posting-then-say = La oferta tal como estaba el { $day }
applications-posting-then-none = No se guardó ninguna copia de la oferta con esta candidatura.
applications-posting-then-no-text = El { $day } solo se conocía el título.
applications-posting-then-read-failed = No se pudo abrir la oferta
applications-documents-sent-failed = No se pudieron marcar como enviados. Inténtalo de nuevo.

applications-week-loading = Cargando esta semana…
applications-week-load-failed = No se pudo cargar esta semana
applications-week-span = Del { $start } al { $end }
applications-week-none = Nada se movió y no vence nada.
applications-week-moved = Qué se movió
applications-week-move = De { $from } a { $to }
applications-week-joined = Guardado en { $to }
applications-week-by-assistant = Por tu asistente
applications-week-entered-label = Movidos a cada etapa esta semana
applications-week-entered = { $stage } { $count }
applications-week-filter-moved = Movido a
applications-week-filter-due = Vence
applications-week-due-steps = Próximos pasos
applications-week-due-interviews = Entrevistas
applications-week-still = Qué no se movió
applications-week-still-since = { $days ->
        [one] { $stage } desde hace { $days } día
        [many] { $stage } desde hace { $days } de días
       *[other] { $stage } desde hace { $days } días
    }
applications-week-due = Qué vence
applications-week-due-overdue = Vencido

applications-capture-step-title = Añadir un siguiente paso
applications-capture-comment-title = Añadir un comentario
applications-capture-save-title = Guardar un puesto
applications-capture-role-meta = { $company } · { $stage }
applications-capture-change = Cambiar
applications-capture-hint-choose = elegir
applications-capture-loading = Cargando puestos…
applications-capture-role-failed = No se pudo cargar este puesto
applications-capture-find = Buscar un puesto
applications-capture-find-hint = Escribe un título o una empresa para buscar un puesto en el Radar.
applications-capture-find-failed = No se pudieron cargar los puestos
applications-capture-matches = Puestos que coinciden
applications-capture-no-matches = Ningún puesto coincide.
applications-capture-board-empty = Aún no hay nada en tu seguimiento. Guarda un puesto primero.
applications-capture-saved-already = Este puesto ya está en tu seguimiento.
applications-capture-step = Siguiente paso
applications-capture-comment = Comentario
applications-capture-due = Vence
applications-capture-due-today = Hoy
applications-capture-due-tomorrow = Mañana
applications-capture-due-week = La semana que viene
applications-capture-due-pick = Elegir un día
applications-capture-failed = No se pudo guardar. Inténtalo de nuevo.
applications-capture-failed-on = No se pudo guardar el texto en { $title }. Inténtalo de nuevo.
applications-capture-cancel = Cancelar
applications-capture-step-add = Añadir paso
applications-capture-comment-add = Añadir comentario
applications-capture-save = Guardar puesto
applications-capture-step-added = Siguiente paso añadido a { $title }.
applications-capture-comment-added = Comentario añadido a { $title }.
applications-capture-saved = Se guardó { $title } en tu seguimiento.
applications-menu-add-step = Añadir un siguiente paso
applications-menu-add-comment = Añadir un comentario
applications-composer-step = Añadir un siguiente paso a { $title }
applications-composer-comment = Añadir un comentario a { $title }
applications-feed-round-added = Ronda añadida: { $label }
applications-feed-round-dated = Ronda movida: { $label }
applications-feed-round-cancelled = Ronda cancelada: { $label }
applications-feed-from-calendar = desde tu calendario
applications-feed-from-mail = desde el correo de un reclutador
applications-proposals = Cambios propuestos a las rondas
applications-proposal-add = Nueva ronda: { $label }, { $when }
applications-proposal-date = Mover { $label } a { $when }
applications-proposal-cancel = Cancelar { $label }
applications-proposal-from-mail = De un correo de un reclutador, leído por tu asistente
applications-proposal-from-calendar = De una invitación en tu calendario
applications-proposal-accept = Aceptar
applications-proposal-dismiss = Ahora no
applications-proposal-accept-label = Aceptar: { $what }
applications-proposal-dismiss-label = Ahora no: { $what }
