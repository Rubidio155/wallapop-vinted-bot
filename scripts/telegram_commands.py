import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ConversationHandler,
)

from scripts.database import (
    add_alert,
    add_periodic_search,
    get_ads_by_query,
    get_alert_by_id,
    get_alerts,
    get_alerts_by_chat_id,
    get_all_config,
    get_config,
    get_unique_search_queries,
    remove_ads_by_query,
    remove_alert,
    remove_all_ads,
    remove_all_alerts_by_chat_id,
    save_ads,
    set_config,
)
from scripts.utils import (
    VintedBlockedException,
    export_to_excel,
    generate_stats_image,
    search_vinted,
    search_wallapop,
)

# Configuración de logging
logger = logging.getLogger(__name__)

# Estados de la conversación
GET_MIN_PRICE, GET_MAX_PRICE, GET_CONDITION = range(3)
AWAITING_VALUE = range(3, 4)


async def start(update, context):
    """Envía un mensaje de bienvenida cuando se ejecuta el comando /start."""
    user = update.effective_user
    welcome_message = (
        f"¡Hola, {user.first_name}! 👋\n\n"
        f"Soy tu bot de monitorización para Wallapop y Vinted.\n\n"
        f"Puedes usar el comando /help para ver qué puedo hacer y /config para ajustar la configuración."
    )
    await update.message.reply_html(welcome_message)


async def help_command(update, context):
    """Envía un mensaje con los comandos disponibles."""
    help_text = (
        "Aquí tienes los comandos que puedes usar:\n\n"
        "🔹 /start - Inicia la conversación conmigo.\n"
        "🔹 /help - Muestra este mensaje de ayuda.\n"
        "🔹 /save <búsqueda> [plataforma] - Guarda y monitoriza una búsqueda. Plataformas: vinted, wallapop (ambas por defecto).\n"
        "🔹 /stats - Muestra estadísticas de una búsqueda guardada.\n"
        "🔹 /remove [all] - Elimina una búsqueda guardada (o 'all' para eliminarlas todas).\n"
        "🔹 /export - Exporta los datos de una búsqueda a un archivo .xlsx.\n"
        "🔹 /alert <búsqueda> [plataforma] [--filter] - Crea una alerta para una búsqueda con notificaciones.\n"
        "🔹 /stop [all] - Detiene una alerta (o 'all' para detener todas) \n"
        "🔹 /config - Muestra y permite cambiar la configuración del bot.\n"
    )
    await update.message.reply_text(help_text)


async def save_command(update, context):
    """Guarda los resultados de una búsqueda en la base de datos y la añade a la monitorización periódica."""
    args = context.args
    if not args:
        searches = get_unique_search_queries()
        if searches:
            message = "Por favor, proporciona un término de búsqueda. Ejemplo: /save zapatillas nike\n\nBúsquedas guardadas:\n"
            message += "\n".join(
                [f"- {search[0]} ({search[1] or 'todas'})" for search in searches]
            )
        else:
            message = "Por favor, proporciona un término de búsqueda. Ejemplo: /save zapatillas nike"
        await update.message.reply_text(message)
        return

    verbose_level = 0
    if "--debug" in args:
        verbose_level = 2
        args.remove("--debug")

    query = " ".join(args)
    platform = None
    if len(args) > 1 and args[-1].lower() in ["vinted", "wallapop"]:
        platform = args[-1].lower()
        query = " ".join(args[:-1])

    await update.message.reply_text(
        f"Buscando y guardando '{query}' en {platform or 'todas las plataformas'}..."
    )

    vinted_ads = []
    wallapop_ads = []
    vinted_blocked = False

    was_vinted_searched = False
    if platform is None or platform == "vinted":
        was_vinted_searched = True
        try:
            vinted_ads = search_vinted(query)
        except VintedBlockedException:
            vinted_blocked = True
            await update.message.reply_html(
                "⛔ <b>VINTED BLOQUEADO</b>\n\n"
                "Vinted ha bloqueado las peticiones.\n\n"
                "📋 <b>Acciones recomendadas:</b>\n"
                "1️⃣ Reinicia el bot\n"
                "2️⃣ Aumenta el intervalo de búsquedas con /config\n"
                "   • Mínimo recomendado: <b>300 segundos (5 minutos)</b>\n\n"
                "💡 Continuando solo con Wallapop..."
            )
        except Exception as e:
            logger.error(f"Error buscando en Vinted: {e}")
            await update.message.reply_text(f"Error buscando en Vinted: {e}")

    was_wallapop_searched = False
    if platform is None or platform == "wallapop":
        was_wallapop_searched = True
        try:
            wallapop_ads = await search_wallapop(query, verbose=verbose_level)
        except Exception as e:
            logger.error(f"Error buscando en Wallapop: {e}")
            await update.message.reply_text(f"Error buscando en Wallapop: {e}")

    all_ads = vinted_ads + wallapop_ads

    if all_ads:
        new_counts = save_ads(all_ads, query)
        interval = int(get_config("save_interval_seconds", "3600"))
        add_periodic_search(query, platform, interval)
        new_vinted = new_counts.get("vinted", 0)
        new_wallapop = new_counts.get("wallapop", 0)
        total_new = new_vinted + new_wallapop

        if total_new > 0:
            message = f"✅ Se han guardado <b>{total_new}</b> anuncios nuevos para '{query}'.\n"
            if was_vinted_searched and not vinted_blocked:
                message += f"<b>Vinted:</b> {new_vinted} elementos nuevos.\n"
            if was_wallapop_searched:
                message += f"<b>Wallapop:</b> {new_wallapop} elementos nuevos.\n"
            message += f"\nLa búsqueda se monitorizará automáticamente cada {interval // 60} minutos."
        else:
            message = f"No se encontraron anuncios nuevos para '{query}'. La búsqueda se monitorizará igualmente cada {interval // 60} minutos."

        await update.message.reply_html(message)
    else:
        await update.message.reply_text(f"No se encontraron anuncios para '{query}'.")


async def stats_command(update, context):
    """Muestra un menú para seleccionar una búsqueda y ver sus estadísticas."""
    # Obtener búsquedas de /save
    searches = get_unique_search_queries()
    
    # Obtener alertas del usuario
    alerts = get_alerts_by_chat_id(update.effective_chat.id)
    
    if not searches and not alerts:
        await update.message.reply_text("❌ No tienes ninguna búsqueda ni alerta guardada.")
        return

    keyboard = []
    
    # 📊 SECCIÓN: Búsquedas de /save
    if searches:
        keyboard.append([InlineKeyboardButton("📦 BÚSQUEDAS GUARDADAS (/save)", callback_data="dummy")])
        
        query_groups = {}
        for query, platform in searches:
            if query not in query_groups:
                query_groups[query] = set()
            query_groups[query].add(platform)

        for query, platforms in sorted(query_groups.items()):
            for platform in platforms:
                if platform is not None:
                    text = f"  📦 {query} ({platform})"
                    callback_data = f"stats|{query}|{platform}"
                    keyboard.append([InlineKeyboardButton(text, callback_data=callback_data)])

            if len(platforms) > 1 or None in platforms:
                text = f"  📦 {query} (todas)"
                callback_data = f"stats|{query}|all"
                keyboard.append([InlineKeyboardButton(text, callback_data=callback_data)])
    
    # 🚨 SECCIÓN: Alertas
    if alerts:
        keyboard.append([InlineKeyboardButton("🔔 ALERTAS ACTIVAS", callback_data="dummy")])
        
        for alert_id, query, platform, min_price, max_price, condition in alerts:
            text = f"  🔔 {query}"
            
            # Añadir info de plataforma
            if platform:
                text += f" ({platform})"
            else:
                text += " (todas)"
            
            # Añadir info de filtros
            filters_info = []
            if (min_price is not None and min_price > 0) or (max_price is not None and max_price > 0):
                price_range = ""
                if min_price and min_price > 0:
                    price_range += f"{min_price}€"
                else:
                    price_range += "0€"
                price_range += "-"
                if max_price and max_price > 0:
                    price_range += f"{max_price}€"
                else:
                    price_range += "∞"
                filters_info.append(price_range)
            
            if condition and condition != "skip":
                condition_names = {
                    "new": "Nuevo",
                    "good": "Buen estado",
                    "acceptable": "Aceptable",
                    "broken": "No funciona"
                }
                filters_info.append(condition_names.get(condition, condition))
            
            if filters_info:
                text += f" [{', '.join(filters_info)}]"
            
            callback_data = f"stats|{query}|{platform or 'all'}|alert"
            keyboard.append([InlineKeyboardButton(text, callback_data=callback_data)])

    if not keyboard:
        await update.message.reply_text("❌ No se pudieron generar las opciones de estadísticas.")
        return

    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "📊 Selecciona la búsqueda o alerta para ver sus estadísticas:", 
        reply_markup=reply_markup
    )


async def remove_command(update, context):
    """Muestra un menú para eliminar búsquedas guardadas."""
    args = context.args
    if args and args[0].lower() == "all":
        # Verificar si hay alertas activas
        alerts = get_alerts()
        if alerts:
            alert_queries = set(alert[2] for alert in alerts)
            await update.message.reply_html(
                f"⚠️ <b>Advertencia:</b> Tienes {len(alerts)} alerta(s) activa(s).\n\n"
                f"Búsquedas con alertas activas:\n"
                + "\n".join([f"  • {q}" for q in alert_queries])
                + "\n\n/remove all NO eliminará los datos de estas alertas.\n"
                "Para eliminar las alertas, usa /stop all primero."
            )

        remove_all_ads()  # Ahora solo elimina búsquedas sin alertas
        await update.message.reply_text("✅ Búsquedas sin alertas activas eliminadas.")
        return

    searches = get_unique_search_queries()
    if not searches:
        await update.message.reply_text("❌ No tienes ninguna búsqueda guardada.")
        return

    keyboard = []

    # Obtener alertas para marcar cuáles tienen alertas activas
    alerts = get_alerts()
    alert_queries = set(alert[2] for alert in alerts)

    for query, platform in searches:
        has_alert = query in alert_queries
        emoji = "🔔" if has_alert else "📦"
        text = f"{emoji} {query} ({platform or 'todas'})"
        callback_data = f"remove|{query}|{platform or 'all'}"
        keyboard.append([InlineKeyboardButton(text, callback_data=callback_data)])

    if searches:
        keyboard.append(
            [
                InlineKeyboardButton(
                    "🗑️ Eliminar Todas (sin alertas)", callback_data="remove|all"
                )
            ]
        )

    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "Selecciona la búsqueda que quieres eliminar:\n\n"
        "🔔 = Tiene alerta activa (usa /stop)\n"
        "📦 = Solo búsqueda de /save",
        reply_markup=reply_markup,
    )


async def export_command(update, context):
    """Muestra un menú para seleccionar una búsqueda y exportarla."""
    # Obtener búsquedas de /save
    searches = get_unique_search_queries()
    
    # Obtener alertas del usuario
    alerts = get_alerts_by_chat_id(update.effective_chat.id)
    
    if not searches and not alerts:
        await update.message.reply_text("❌ No tienes ninguna búsqueda ni alerta guardada.")
        return

    keyboard = []
    
    # 📊 SECCIÓN: Búsquedas de /save
    if searches:
        keyboard.append([InlineKeyboardButton("📦 BÚSQUEDAS GUARDADAS (/save)", callback_data="dummy")])
        
        for query, platform in searches:
            text = f"  📦 {query} ({platform or 'todas'})"
            callback_data = f"export|{query}|{platform or 'all'}"
            keyboard.append([InlineKeyboardButton(text, callback_data=callback_data)])
    
    # 🚨 SECCIÓN: Alertas
    if alerts:
        keyboard.append([InlineKeyboardButton("🔔 ALERTAS ACTIVAS", callback_data="dummy")])
        
        for alert_id, query, platform, min_price, max_price, condition in alerts:
            text = f"  🔔 {query}"
            
            # Añadir info de plataforma
            if platform:
                text += f" ({platform})"
            else:
                text += " (todas)"
            
            # Añadir info de filtros
            filters_info = []
            if (min_price is not None and min_price > 0) or (max_price is not None and max_price > 0):
                price_range = ""
                if min_price and min_price > 0:
                    price_range += f"{min_price}€"
                else:
                    price_range += "0€"
                price_range += "-"
                if max_price and max_price > 0:
                    price_range += f"{max_price}€"
                else:
                    price_range += "∞"
                filters_info.append(price_range)
            
            if condition and condition != "skip":
                condition_names = {
                    "new": "Nuevo",
                    "good": "Buen estado",
                    "acceptable": "Aceptable",
                    "broken": "No funciona"
                }
                filters_info.append(condition_names.get(condition, condition))
            
            if filters_info:
                text += f" [{', '.join(filters_info)}]"
            
            callback_data = f"export|{query}|{platform or 'all'}|alert"
            keyboard.append([InlineKeyboardButton(text, callback_data=callback_data)])

    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "📤 Selecciona la búsqueda o alerta que quieres exportar:", 
        reply_markup=reply_markup
    )


async def alert_command(update, context):
    """Inicia la configuración de una alerta."""
    args = context.args
    if not args:
        alerts = get_alerts_by_chat_id(update.effective_chat.id)
        if not alerts:
            await update.message.reply_text(
                "No tienes ninguna alerta activa. Para crear una, usa /alert <búsqueda>."
            )
        else:
            message = "Tus alertas activas:\n"
            for alert_id, query, platform, min_price, max_price, condition in alerts:
                text = f"- {query} ({platform or 'todas'})"
                if (min_price is not None and min_price > 0) or (
                    max_price is not None and max_price > 0
                ):
                    price_text = ""
                    if min_price is not None and min_price > 0:
                        price_text += f"{min_price}€"
                    else:
                        price_text += "..."
                    price_text += " - "
                    if max_price is not None and max_price > 0:
                        price_text += f"{max_price}€"
                    else:
                        price_text += "..."
                    text += f" [{price_text}]"
                if condition:
                    text += f" [Condición: {condition}]"
                message += text + "\n"
            await update.message.reply_text(message)
        return ConversationHandler.END

    use_filters = "--filter" in args
    if use_filters:
        args.remove("--filter")

    query = " ".join(args)
    platform = None
    if len(args) > 1 and args[-1].lower() in ["vinted", "wallapop"]:
        platform = args[-1].lower()
        query = " ".join(args[:-1])

    context.user_data["alert_details"] = {"query": query, "platform": platform}

    if use_filters:
        await update.message.reply_text(
            "Introduce el precio mínimo (o 0 si no quieres)."
        )
        return GET_MIN_PRICE
    add_alert(update.effective_chat.id, query, platform)
    interval = get_config("alert_interval_seconds", "900")
    interval_minutes = round(int(interval) / 60, 1)
    await update.message.reply_text(
        f"Alerta creada para '{query}'. Se te notificará cada {interval_minutes} minutos."
    )
    return ConversationHandler.END


async def get_min_price(update, context):
    """Guarda el precio mínimo y pide el máximo."""
    try:
        min_price = float(update.message.text)
        context.user_data["alert_details"]["min_price"] = min_price
        await update.message.reply_text(
            "Introduce el precio máximo (o 0 si no quieres)."
        )
        return GET_MAX_PRICE
    except ValueError:
        await update.message.reply_text("Por favor, introduce un número válido.")
        return GET_MIN_PRICE


async def get_max_price(update, context):
    """Guarda el precio máximo y pide la condición."""
    try:
        max_price = float(update.message.text)
        context.user_data["alert_details"]["max_price"] = max_price

        keyboard = [
            [
                InlineKeyboardButton("Como nuevo", callback_data="condition|new"),
                InlineKeyboardButton("En buen estado", callback_data="condition|good"),
            ],
            [
                InlineKeyboardButton("Aceptable", callback_data="condition|acceptable"),
                InlineKeyboardButton("No funciona", callback_data="condition|broken"),
            ],
            [InlineKeyboardButton("Saltar filtro", callback_data="condition|skip")],
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await update.message.reply_text(
            "Selecciona la condición del artículo (solo Wallapop):",
            reply_markup=reply_markup,
        )
        return GET_CONDITION

    except ValueError:
        await update.message.reply_text("Por favor, introduce un número válido.")
        return GET_MAX_PRICE


async def get_condition(update, context):
    """Guarda la condición y crea la alerta."""
    query = update.callback_query
    await query.answer()
    condition = query.data.split("|")[1]

    if condition != "skip":
        context.user_data["alert_details"]["condition"] = condition

    details = context.user_data["alert_details"]
    add_alert(
        query.message.chat_id,
        details["query"],
        details.get("platform"),
        details.get("min_price"),
        details.get("max_price"),
        details.get("condition"),
    )

    interval = get_config("alert_interval_seconds", "900")
    interval_minutes = round(int(interval) / 60, 1)
    await query.edit_message_text(
        f"Alerta creada para '{details['query']}' con filtros de precio y condición. Se te notificará cada {interval_minutes} minutos."
    )
    context.user_data.pop("alert_details", None)
    return ConversationHandler.END


async def cancel(update, context):
    """Cancela la operación actual."""
    context.user_data.pop("alert_details", None)
    await update.message.reply_text("Operación cancelada.")
    return ConversationHandler.END


async def stop_command(update, context):
    """Muestra un menú para detener alertas."""
    args = context.args
    if args and args[0].lower() == "all":
        remove_all_alerts_by_chat_id(update.effective_chat.id)
        await update.message.reply_text("✅ Todas tus alertas han sido eliminadas.")
        return

    alerts = get_alerts_by_chat_id(update.effective_chat.id)

    if not alerts:
        await update.message.reply_text("❌ No tienes ninguna alerta activa.")
        return

    keyboard = []
    for alert_id, query, platform, min_price, max_price, condition in alerts:
        text = f"{query} ({platform or 'todas'})"
        if (min_price is not None and min_price > 0) or (
            max_price is not None and max_price > 0
        ):
            price_text = ""
            if min_price is not None and min_price > 0:
                price_text += f"{min_price}€"
            else:
                price_text += "..."
            price_text += " - "
            if max_price is not None and max_price > 0:
                price_text += f"{max_price}€"
            else:
                price_text += "..."
            text += f" [{price_text}]"
        if condition:
            text += f" [Condición: {condition}]"

        callback_data = f"stop|{alert_id}"
        keyboard.append([InlineKeyboardButton(text, callback_data=callback_data)])

    if alerts:
        keyboard.append(
            [InlineKeyboardButton("🛑 Detener Todas", callback_data="stop|all")]
        )

    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "Selecciona la alerta que quieres detener:", reply_markup=reply_markup
    )


async def config_command(update, context):
    """Muestra el menú de configuración."""
    config = get_all_config()
    text = "🔧 **Configuración Actual**\n\n"
    text += f"- **Intervalo de Alertas**: {config.get('alert_interval_seconds', 'N/A')} segundos\n"
    text += "_Cada cuántos segundos se envían las notificaciones de nuevos anuncios de /alert._\n\n"
    text += f"- **Intervalo de Búsquedas**: {config.get('search_interval_seconds', 'N/A')} segundos\n"
    text += "_Cada cuántos segundos se buscan nuevos anuncios para las alertas de /alert._\n\n"
    text += f"- **Intervalo de /save**: {config.get('save_interval_seconds', 'N/A')} segundos\n"
    text += "_Cada cuántos segundos se buscan nuevos anuncios para /save._\n\n"
    text += "Selecciona qué quieres cambiar:"

    keyboard = [
        [
            InlineKeyboardButton(
                "Intervalo de Alertas", callback_data="config|alert_interval_seconds"
            )
        ],
        [
            InlineKeyboardButton(
                "Intervalo de Búsquedas", callback_data="config|search_interval_seconds"
            )
        ],
        [
            InlineKeyboardButton(
                "Intervalo de /save", callback_data="config|save_interval_seconds"
            )
        ],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        text, reply_markup=reply_markup, parse_mode="Markdown"
    )
    return ConversationHandler.END


async def received_config_value(update, context):
    """Guarda el nuevo valor de configuración recibido."""
    new_value = update.message.text
    key_to_change = context.user_data.get("key_to_change")

    if not key_to_change:
        await update.message.reply_text(
            "Ha ocurrido un error. Por favor, inténtalo de nuevo con /config."
        )
        return ConversationHandler.END

    try:
        # Validar que el valor es un número entero positivo
        if int(new_value) > 0:
            if key_to_change == "search_interval_seconds" and int(new_value) < 60:
                await update.message.reply_text(
                    "⚠️ Advertencia: Un intervalo de búsqueda de alertas muy bajo puede causar un bloqueo de IP. Se recomienda un mínimo de 60 segundos."
                )
            elif key_to_change == "alert_interval_seconds" and int(new_value) < 300:
                await update.message.reply_text(
                    "⚠️ Advertencia: Un intervalo de envío de notificaciones muy bajo puede causar un bloqueo de IP. Se recomienda un mínimo de 300 segundos."
                )

            set_config(key_to_change, new_value)
            await update.message.reply_text(
                f"✅ Configuración '{key_to_change}' actualizada a {new_value}."
            )
        else:
            await update.message.reply_text("❌ El valor debe ser un número positivo.")
    except ValueError:
        await update.message.reply_text("❌ Por favor, introduce un número válido.")

    context.user_data.pop("key_to_change", None)
    return ConversationHandler.END


async def button(update, context):
    """Maneja los botones de la botonera inline."""
    query = update.callback_query
    await query.answer()

    try:
        action, *params = query.data.split("|")
        
        # Ignorar botones de cabecera
        if action == "dummy":
            return ConversationHandler.END

        if action == "config":
            key = params[0]
            context.user_data["key_to_change"] = key
            await query.edit_message_text(
                f"Introduce el nuevo valor para '{key}' (en segundos):"
            )
            return AWAITING_VALUE

        if action == "stop":
            if params and params[0] == "all":
                alerts = get_alerts_by_chat_id(query.message.chat_id)
                for alert in alerts:
                    _, search_query, platform, _, _, _ = alert
                    remove_ads_by_query(search_query, platform)
                remove_all_alerts_by_chat_id(query.message.chat_id)
                await query.edit_message_text(
                    text="✅ Todas las alertas y sus datos han sido eliminados."
                )
            else:
                alert_id = int(params[0])
                alert = get_alert_by_id(alert_id)
                if alert:
                    _, _, search_query, platform, _, _, _ = alert
                    remove_ads_by_query(search_query, platform)
                remove_alert(alert_id)
                await query.edit_message_text(
                    text="✅ La alerta y sus datos han sido eliminados correctamente."
                )

        elif action == "remove":
            if params and params[0] == "all":
                # Verificar alertas
                alerts = get_alerts()
                if alerts:
                    alert_queries = set(alert[2] for alert in alerts)
                    remove_all_ads()
                    await query.edit_message_text(
                        text=f"✅ Búsquedas sin alertas eliminadas.\n\n"
                        f"ℹ️ Se mantuvieron los datos de {len(alert_queries)} búsqueda(s) con alertas activas.\n\n"
                        f"Para eliminar las alertas, usa /stop all"
                    )
                else:
                    remove_all_ads()
                    await query.edit_message_text(
                        text="✅ Todas las búsquedas han sido eliminadas."
                    )
            else:
                query_text = params[0]
                platform = params[1] if params[1] != "all" else None

                # Verificar si esta búsqueda tiene una alerta activa
                alerts = get_alerts()
                has_alert = any(alert[2] == query_text for alert in alerts)

                if has_alert:
                    await query.edit_message_text(
                        text=f"⚠️ La búsqueda '{query_text}' tiene una alerta activa.\n\n"
                        f"No se pueden eliminar los datos mientras la alerta esté activa.\n"
                        f"Usa /stop para detener la alerta primero."
                    )
                else:
                    remove_ads_by_query(query_text, platform)
                    await query.edit_message_text(
                        text=f"✅ Búsqueda '{query_text}' eliminada."
                    )

        elif action == "stats":
            query_text = params[0]
            platform = params[1] if params[1] != "all" else None
            is_alert = len(params) > 2 and params[2] == "alert"
            
            source_emoji = "🔔" if is_alert else "📦"
            await query.edit_message_text(
                f"{source_emoji} Generando estadísticas para '{query_text}'..."
            )
            
            ads = get_ads_by_query(query_text, platform)
            if ads:
                stats_text, image = generate_stats_image(ads, query_text)
                
                # Añadir info sobre el origen
                source_text = "🔔 <b>Alerta activa</b>" if is_alert else "📦 <b>Búsqueda guardada</b>"
                stats_message = f"{source_text}\n\n{stats_text}"
                
                await context.bot.send_message(
                    chat_id=query.message.chat_id, 
                    text=stats_message, 
                    parse_mode="HTML"
                )
                await context.bot.send_photo(chat_id=query.message.chat_id, photo=image)
                await query.edit_message_text(
                    f"✅ Estadísticas de '{query_text}' generadas."
                )
            else:
                await query.edit_message_text(
                    f"❌ No se encontraron datos para la búsqueda '{query_text}'."
                )

        elif action == "export":
            query_text = params[0]
            platform = params[1] if params[1] != "all" else None
            is_alert = len(params) > 2 and params[2] == "alert"
            
            source_emoji = "🔔" if is_alert else "📦"
            await query.edit_message_text(
                f"{source_emoji} Exportando datos para '{query_text}'..."
            )
            
            ads = get_ads_by_query(query_text, platform)
            if ads:
                excel_file = export_to_excel(ads, query_text)
                
                # Nombre de archivo diferenciado
                filename_prefix = "alerta" if is_alert else "busqueda"
                filename = f"{filename_prefix}_{query_text.replace(' ', '_')}.xlsx"
                
                await context.bot.send_document(
                    chat_id=query.message.chat_id,
                    document=excel_file,
                    filename=filename,
                )
                await query.edit_message_text(
                    f"✅ Exportación de '{query_text}' completada."
                )
            else:
                await query.edit_message_text(
                    f"❌ No se encontraron datos para la búsqueda '{query_text}'."
                )

        else:
            await query.edit_message_text(text="❌ Opción no válida.")

    except Exception as e:
        logger.error(f"❌ Error procesando callback: {e}", exc_info=True)
        await query.edit_message_text(text=f"❌ Error: {e!s}")
    return ConversationHandler.END
