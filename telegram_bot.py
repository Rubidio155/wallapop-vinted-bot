import logging
import os
import threading
import time

from dotenv import load_dotenv
from telegram import Bot, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from scripts.alert_system import find_new_ads_job, send_pending_notifications_job
from scripts.database import get_config, initialize_database
from scripts.periodic_search import periodic_search_job

# Importar comandos y lógica de negocio
from scripts.telegram_commands import (
    AWAITING_VALUE,
    GET_CONDITION,
    GET_MAX_PRICE,
    GET_MIN_PRICE,
    alert_command,
    button,
    cancel,
    config_command,
    export_command,
    get_condition,
    get_max_price,
    get_min_price,
    help_command,
    received_config_value,
    remove_command,
    save_command,
    start,
    stats_command,
    stop_command,
)

# Configuración de logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)


async def unknown_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Maneja los comandos no reconocidos."""
    await update.message.reply_text(
        "Comando no reconocido. Usa /help para ver la lista de comandos disponibles."
    )


def run_periodic_searches():
    """Ejecuta las búsquedas periódicas para /save."""
    import asyncio
    
    while True:
        try:
            logger.info("Ejecutando ciclo de búsquedas periódicas (/save)...")
            # Crear un nuevo event loop para este hilo
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(periodic_search_job(None))
            loop.close()
        except Exception as e:
            logger.error(f"Error en ciclo de búsquedas periódicas: {e}")
        interval = int(get_config("save_interval_seconds", "3600"))
        time.sleep(interval)


def run_alert_finder():
    """Busca nuevos anuncios para las alertas activas."""
    import asyncio
    
    while True:
        try:
            logger.info("Ejecutando ciclo de BÚSQUEDA de alertas...")
            # Crear un nuevo event loop para este hilo
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            bot = Bot(os.getenv("TELEGRAM_BOT_TOKEN"))
            loop.run_until_complete(find_new_ads_job(bot))
            loop.close()
        except Exception as e:
            logger.error(f"Error en ciclo de búsqueda de alertas: {e}")
        interval = int(get_config("search_interval_seconds", "120"))
        time.sleep(interval)


def run_notification_sender():
    """Envía las notificaciones de anuncios pendientes."""
    import asyncio
    
    while True:
        try:
            logger.info("Ejecutando ciclo de ENVÍO de notificaciones...")
            # Crear un nuevo event loop para este hilo
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            bot = Bot(os.getenv("TELEGRAM_BOT_TOKEN"))
            loop.run_until_complete(send_pending_notifications_job(bot))
            loop.close()
        except Exception as e:
            logger.error(f"Error en ciclo de envío de notificaciones: {e}")
        interval = int(get_config("alert_interval_seconds", "1800"))
        logger.info(
            f"Esperando {interval} segundos para el próximo ciclo de envío de notificaciones."
        )
        time.sleep(interval)

def main() -> None:
    """Inicia el bot de Telegram."""
    initialize_database()
    load_dotenv()

    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        logger.error("No se encontró TELEGRAM_BOT_TOKEN.")
        return

    global application
    application = Application.builder().token(token).build()

    # Handlers de conversación
    alert_conv_handler = ConversationHandler(
        entry_points=[CommandHandler("alert", alert_command)],
        states={
            GET_MIN_PRICE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_min_price)
            ],
            GET_MAX_PRICE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_max_price)
            ],
            GET_CONDITION: [
                CallbackQueryHandler(get_condition, pattern="^condition.*")
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    config_conv_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(button, pattern="^config.*")],
        states={
            AWAITING_VALUE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, received_config_value)
            ]
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        conversation_timeout=60,
    )

    # Registrar handlers
    application.add_handler(CommandHandler("config", config_command))
    application.add_handler(alert_conv_handler)
    application.add_handler(config_conv_handler)
    # ... otros CommandHandlers ...
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("save", save_command))
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(CommandHandler("remove", remove_command))
    application.add_handler(CommandHandler("export", export_command))
    application.add_handler(CommandHandler("stop", stop_command))

    application.add_handler(CallbackQueryHandler(button))

    # Handler para comandos no reconocidos (debe ir al final)
    application.add_handler(MessageHandler(filters.COMMAND, unknown_command))

    # Iniciar hilos de fondo
    threading.Thread(target=run_periodic_searches, daemon=True).start()
    threading.Thread(target=run_alert_finder, daemon=True).start()
    threading.Thread(target=run_notification_sender, daemon=True).start()

    logger.info("Iniciando bot de Telegram...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
