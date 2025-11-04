import logging

from telegram import Bot

from scripts.database import (
    get_alerts,
    get_unsent_ads_by_chat_id,
    mark_ads_as_sent,
    save_ads,
)
from scripts.utils import VintedBlockedException, search_vinted, search_wallapop

logger = logging.getLogger(__name__)


async def find_new_ads_job(bot: Bot):
    """Busca nuevos anuncios para todas las alertas activas y los guarda en la BD."""
    logger.info("Iniciando ciclo de búsqueda de nuevos anuncios...")
    alerts = get_alerts()
    if not alerts:
        logger.info("No hay alertas activas para buscar.")
        return

    for alert in alerts:
        id, chat_id, search_query, platform, min_price, max_price, condition = alert
        try:
            new_ads = []
            vinted_blocked = False

            if platform is None or platform == "vinted":
                try:
                    new_ads.extend(search_vinted(search_query))
                except VintedBlockedException as e:
                    vinted_blocked = True
                    logger.error(f"🚫 Vinted bloqueado: {e}")
                    # Enviar mensaje al usuario
                    try:
                        await bot.send_message(
                            chat_id=chat_id,
                            text=(
                                "⛔ <b>VINTED BLOQUEADO</b>\n\n"
                                f"Vinted ha bloqueado las peticiones para la búsqueda '<b>{search_query}</b>'.\n\n"
                                "📋 <b>Acciones recomendadas:</b>\n"
                                "1️⃣ Reinicia el bot\n"
                                "2️⃣ Aumenta el intervalo de búsquedas con /config\n"
                                "   • Mínimo recomendado: <b>900 segundos (15 minutos)</b>\n\n"
                                "💡 Mientras tanto, seguiremos buscando en Wallapop."
                            ),
                            parse_mode="HTML",
                        )
                    except Exception as msg_error:
                        logger.error(
                            f"Error enviando notificación de bloqueo: {msg_error}"
                        )

            if platform is None or platform == "wallapop":
                wallapop_ads = await search_wallapop(search_query)
                new_ads.extend(wallapop_ads)
                
                # 🔍 DESCUBRIR CONDICIONES
                from scripts.utils import log_all_wallapop_conditions
                log_all_wallapop_conditions(wallapop_ads)
                
            logger.info(f"📦 Anuncios encontrados ANTES de filtrar: {len(new_ads)}")

            # Filtrar por precio
            if min_price is not None and min_price > 0:
                before = len(new_ads)
                filtered_ads = []
                for ad in new_ads:
                    try:
                        # Extraer precio numérico correctamente
                        price_str = ad["price"].split()[0].replace(',', '.')
                        price_value = float(price_str)
                        if price_value >= min_price:
                            filtered_ads.append(ad)
                    except (ValueError, IndexError, AttributeError) as e:
                        logger.warning(f"Error extrayendo precio de {ad.get('title')}: {e}")
                        # Mantener el anuncio si no podemos verificar el precio
                        filtered_ads.append(ad)
                
                new_ads = filtered_ads
                logger.info(
                    f"💰 Filtro precio mínimo ({min_price}€): {before} → {len(new_ads)}"
                )

            if max_price is not None and max_price > 0:
                before = len(new_ads)
                filtered_ads = []

                for ad in new_ads:
                    try:
                        # Extraer precio numérico correctamente
                        price_str = ad["price"].split()[0].replace(',', '.')
                        price_value = float(price_str)
                        if price_value <= max_price:
                            filtered_ads.append(ad)
                    except (ValueError, IndexError, AttributeError) as e:
                        logger.warning(f"Error extrayendo precio de {ad.get('title')}: {e}")
                        # Mantener el anuncio si no podemos verificar el precio
                        filtered_ads.append(ad)
                
                new_ads = filtered_ads
                logger.info(
                    f"💰 Filtro precio mínimo ({min_price}€): {before} → {len(new_ads)}"
                )

            # Filtrar por condición (solo para Wallapop)
            if condition and condition != "skip":
                before = len(new_ads)
                
                # Mapeo COMPLETO basado en condiciones reales de Wallapop
                condition_map = {
                    "new": ["Nuevo", "Como nuevo", "Sin abrir", "Sin estrenar"],
                    "good": ["Buen estado"],
                    "acceptable": ["En condiciones aceptables"],
                    "broken": ["Lo ha dado todo"],
                }

                condition_list = condition_map.get(condition, [])
                logger.info(
                    f"🏷️ Aplicando filtro de condición: '{condition}' → {condition_list}"
                )

                if condition_list:
                    # Contar anuncios de Wallapop antes del filtro
                    wallapop_before = len([ad for ad in new_ads if ad.get("platform") == "wallapop"])
                    
                    # Mostrar qué condiciones tienen los anuncios
                    wallapop_conditions = [
                        ad.get("condition") 
                        for ad in new_ads 
                        if ad.get("platform") == "wallapop" and ad.get("condition")
                    ]
                    if wallapop_conditions:
                        logger.info(f"📋 Condiciones presentes: {set(wallapop_conditions)}")
                    
                    logger.info(f"📦 Wallapop antes del filtro: {wallapop_before}")
                    
                    # FILTRAR
                    new_ads = [
                        ad
                        for ad in new_ads
                        if (ad.get("platform") == "vinted")  # Vinted siempre pasa
                        or (
                            ad.get("platform") == "wallapop"
                            and ad.get("condition") in condition_list  # ✅ Usar 'in' con lista
                        )
                    ]
                    
                    wallapop_after = len([ad for ad in new_ads if ad.get("platform") == "wallapop"])
                    logger.info(
                        f"🏷️ Filtro aplicado: {before} → {len(new_ads)} "
                        f"(Wallapop: {wallapop_before} → {wallapop_after})"
                    )

            logger.info(f"✅ Anuncios DESPUÉS de filtrar: {len(new_ads)}")

            if new_ads:
                saved_counts = save_ads(new_ads, search_query)
                logger.info(f"💾 Anuncios guardados: {saved_counts}")
            else:
                logger.info(
                    "⚠️ No hay anuncios nuevos para guardar después de aplicar filtros"
                )

        except Exception as e:
            logger.error(
                f"❌ Error procesando la alerta para '{search_query}': {e}",
                exc_info=True,
            )


async def send_pending_notifications_job(bot: Bot):
    """Envía notificaciones para todos los anuncios pendientes."""
    logger.info("Iniciando ciclo de envío de notificaciones...")

    all_alerts = get_alerts()
    chat_ids = set(alert[1] for alert in all_alerts)

    for chat_id in chat_ids:
        try:
            unsent_ads = get_unsent_ads_by_chat_id(chat_id)
            logger.info(
                f"Chat {chat_id}: Encontrados {len(unsent_ads)} anuncios pendientes de enviar."
            )
            if not unsent_ads:
                continue

            logger.info(
                f"Enviando {len(unsent_ads)} notificaciones pendientes al chat {chat_id}."
            )
            sent_ad_ids = []
            
            sent_count = 0
                        
            for ad_tuple in unsent_ads:
                (
                    ad_id,
                    title,
                    price,
                    url,
                    platform,
                    image_url,
                    search_query,
                    description,
                    condition,
                    seller_username,
                    seller_link,
                ) = ad_tuple

                caption = (
                    f"🚨 ¡Alerta para '{search_query}'!\n\n"
                    f"<b>Título:</b> {title}\n"
                    f"<b>Precio:</b> {price}\n"
                    f"<b>Plataforma:</b> {platform}\n"
                )

                if condition:
                    caption += f"<b>Condición:</b> {condition}\n"
                if seller_username:
                    caption += f'<b>Vendedor:</b> <a href="{seller_link}">{seller_username}</a>\n'

                caption += f'<a href="{url}">Ver anuncio</a>'
                parse_mode = "HTML"

                try:
                    if image_url:
                        await bot.send_photo(
                            chat_id=chat_id,
                            photo=image_url,
                            caption=caption,
                            parse_mode=parse_mode,
                        )
                    else:
                        await bot.send_message(
                            chat_id=chat_id,
                            text=caption,
                            parse_mode=parse_mode,
                            disable_web_page_preview=False,
                        )
                    sent_ad_ids.append(ad_id)
                    sent_count += 1
                    
                    # Cada 20 mensajes, hacer una pausa más larga
                    import asyncio
                    if sent_count % 20 == 0:
                        logger.info(f"⏸️ Pausa de seguridad tras {sent_count} mensajes...")
                        await asyncio.sleep(1)
                    
                except Exception as e:
                    if "Flood control" in str(e):
                        logger.warning(f"⚠️ Flood control detectado en mensaje {sent_count}. Pausando 30s...")
                        await asyncio.sleep(10)  # Pausa larga si hay flood control
                        # Reintentar este mensaje
                        try:
                            if image_url:
                                await bot.send_photo(
                                    chat_id=chat_id,
                                    photo=image_url,
                                    caption=caption,
                                    parse_mode=parse_mode,
                                )
                            else:
                                await bot.send_message(
                                    chat_id=chat_id,
                                    text=caption,
                                    parse_mode=parse_mode,
                                    disable_web_page_preview=False,
                                )
                            sent_ad_ids.append(ad_id)
                        except Exception as retry_error:
                            logger.error(f"❌ Error en reintento para anuncio {ad_id}: {retry_error}")
                    else:
                        logger.error(f"Error enviando notificación para el anuncio {ad_id}: {e}")

            if sent_ad_ids:
                mark_ads_as_sent(sent_ad_ids)

        except Exception as e:
            logger.error(f"Error procesando notificaciones para el chat {chat_id}: {e}")
