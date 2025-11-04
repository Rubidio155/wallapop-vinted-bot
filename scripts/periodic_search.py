import logging

from telegram.ext import ContextTypes

from scripts.database import (
    get_ads_by_query,
    get_db_connection,
    get_periodic_searches_due,
    save_ads,
    update_last_executed,
)
from scripts.utils import search_vinted, search_wallapop

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)


async def update_search(search_query, platform):
    """Actualiza una búsqueda, guardando anuncios nuevos y eliminando los antiguos."""
    logger.info(
        f"Actualizando búsqueda: '{search_query}' en {platform or 'todas las plataformas'}"
    )

    try:
        # Obtener los anuncios nuevos
        new_ads = []
        if platform is None or platform == "vinted":
            new_ads.extend(search_vinted(search_query))
        if platform is None or platform == "wallapop":
            new_ads.extend(await search_wallapop(search_query))

        # Obtener los anuncios existentes
        existing_ads = get_ads_by_query(search_query, platform)
        existing_ad_urls = {ad[2] for ad in existing_ads}

        # Guardar los anuncios nuevos
        if new_ads:
            save_ads(new_ads, search_query)

        # Identificar y eliminar los anuncios antiguos
        new_ad_urls = {ad["url"] for ad in new_ads}
        ads_to_remove = existing_ad_urls - new_ad_urls

        if ads_to_remove:
            with get_db_connection() as conn:
                cursor = conn.cursor()
                for url in ads_to_remove:
                    cursor.execute(
                        "DELETE FROM ads WHERE url = ? AND search_query = ?",
                        (url, search_query),
                    )
                conn.commit()
            logger.info(
                f"Se eliminaron {len(ads_to_remove)} anuncios antiguos para '{search_query}'."
            )

        # Actualizar el timestamp de última ejecución
        update_last_executed(search_query, platform)

    except Exception as e:
        logger.error(f"Error actualizando la búsqueda '{search_query}': {e}")


async def periodic_search_job(context: ContextTypes.DEFAULT_TYPE):
    """Job para ejecutar las búsquedas periódicas que corresponda."""
    searches = get_periodic_searches_due()

    if not searches:
        logger.info("No hay búsquedas periódicas que ejecutar en este momento.")
    else:
        for search_query, platform, interval in searches:
            logger.info(
                f"Ejecutando búsqueda: '{search_query}' (intervalo: {interval}s)"
            )
            await update_search(search_query, platform)
