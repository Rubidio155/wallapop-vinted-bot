import logging
import sqlite3
from contextlib import contextmanager

logger = logging.getLogger(__name__)

DATABASE_FILE = "item_data.db"


@contextmanager
def get_db_connection():
    """Gestiona la conexión con la base de datos."""
    conn = sqlite3.connect(DATABASE_FILE)
    try:
        yield conn
    finally:
        conn.close()


def remove_all_ads():
    """Elimina todos los anuncios y búsquedas periódicas que NO estén asociados a alertas activas."""
    with get_db_connection() as conn:
        cursor = conn.cursor()

        # Obtener búsquedas que tienen alertas activas
        cursor.execute("SELECT DISTINCT search_query FROM alerts")
        protected_queries = [row[0] for row in cursor.fetchall()]

        if protected_queries:
            # Eliminar solo los anuncios que NO están en alertas activas
            placeholders = ",".join(["?" for _ in protected_queries])
            cursor.execute(
                f"DELETE FROM ads WHERE search_query NOT IN ({placeholders})",
                protected_queries,
            )
            cursor.execute(
                f"DELETE FROM periodic_searches WHERE search_query NOT IN ({placeholders})",
                protected_queries,
            )

            conn.commit()
            logger.info(
                f"Anuncios eliminados. Se mantuvieron datos de {len(protected_queries)} alertas activas."
            )
        else:
            # No hay alertas, borrar todo
            cursor.execute("DELETE FROM ads")
            cursor.execute("DELETE FROM periodic_searches")
            conn.commit()
            logger.info("Todos los anuncios han sido eliminados.")


def remove_all_ads_force():
    """Elimina TODOS los anuncios y búsquedas, incluso los de alertas activas."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM ads")
        cursor.execute("DELETE FROM periodic_searches")
        conn.commit()
    logger.info("TODOS los anuncios han sido eliminados (incluyendo datos de alertas).")


def initialize_database():
    """Inicializa la base de datos y crea las tablas si no existen."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                price REAL NOT NULL,
                url TEXT NOT NULL,
                platform TEXT NOT NULL,
                search_query TEXT NOT NULL,
                image_url TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                notified BOOLEAN DEFAULT 0,
                description TEXT,
                condition TEXT,
                seller_username TEXT,
                seller_link TEXT,
                UNIQUE(url, search_query)
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS periodic_searches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                search_query TEXT NOT NULL,
                platform TEXT,
                interval INTEGER DEFAULT 3600,
                last_executed TIMESTAMP,
                UNIQUE(search_query, platform)
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                search_query TEXT NOT NULL,
                platform TEXT,
                min_price REAL,
                max_price REAL,
                condition TEXT
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS config (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        # Migraciones
        try:
            cursor.execute("ALTER TABLE ads ADD COLUMN image_url TEXT")
        except sqlite3.OperationalError:
            pass
        try:
            cursor.execute("ALTER TABLE ads ADD COLUMN notified BOOLEAN DEFAULT 0")
        except sqlite3.OperationalError:
            pass
        try:
            cursor.execute("ALTER TABLE ads ADD COLUMN description TEXT")
        except sqlite3.OperationalError:
            pass
        try:
            cursor.execute("ALTER TABLE ads ADD COLUMN condition TEXT")
        except sqlite3.OperationalError:
            pass
        try:
            cursor.execute("ALTER TABLE ads ADD COLUMN seller_username TEXT")
        except sqlite3.OperationalError:
            pass
        try:
            cursor.execute("ALTER TABLE ads ADD COLUMN seller_link TEXT")
        except sqlite3.OperationalError:
            pass
        try:
            cursor.execute("ALTER TABLE alerts ADD COLUMN condition TEXT")
        except sqlite3.OperationalError:
            pass

        # Insertar valores por defecto para la configuración
        default_config = {
            "alert_interval_seconds": "900",  # 15 minutos
            "search_interval_seconds": "180",  # 3 minutos
            "save_interval_seconds": "3600",  # 1 hora
        }
        for key, value in default_config.items():
            cursor.execute(
                "INSERT OR IGNORE INTO config (key, value) VALUES (?, ?)", (key, value)
            )

        conn.commit()
    print("Base de datos inicializada correctamente.")


def get_config(key: str, default: str = None) -> str:
    """Obtiene un valor de configuración de la base de datos."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM config WHERE key = ?", (key,))
        result = cursor.fetchone()
        return result[0] if result else default


def set_config(key: str, value: str):
    """Establece un valor de configuración en la base de datos."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)", (key, value)
        )
        conn.commit()


def get_all_config() -> dict:
    """Obtiene toda la configuración de la base de datos."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT key, value FROM config")
        return {row[0]: row[1] for row in cursor.fetchall()}


def save_ads(ads, search_query):
    """Guarda una lista de anuncios en la base de datos."""
    new_ads_counts = {"vinted": 0, "wallapop": 0}
    with get_db_connection() as conn:
        cursor = conn.cursor()
        for ad in ads:
            platform = ad.get("platform")
            cursor.execute(
                "SELECT id FROM ads WHERE url = ? AND search_query = ?",
                (ad["url"], search_query),
            )
            if cursor.fetchone() is None:
                cursor.execute(
                    """
                    INSERT INTO ads (title, price, url, platform, search_query, image_url, notified, description, condition, seller_username, seller_link)
                    VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                    (
                        ad["title"],
                        ad["price"],
                        ad["url"],
                        platform,
                        search_query,
                        ad.get("image_url"),
                        ad.get("description"),
                        ad.get("condition"),
                        ad.get("seller_username"),
                        ad.get("seller_link"),
                    ),
                )
                if platform in new_ads_counts:
                    new_ads_counts[platform] += 1
        conn.commit()
    return new_ads_counts


def get_unsent_ads_by_chat_id(chat_id: int):
    """Obtiene todos los anuncios no enviados para las alertas de un chat específico."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT DISTINCT 
                a.id, a.title, a.price, a.url, a.platform, a.image_url, 
                a.search_query, a.description, a.condition, a.seller_username, 
                a.seller_link,
                al.min_price, al.max_price, al.condition as alert_condition
            FROM ads a
            JOIN alerts al ON (
                a.search_query = al.search_query 
                AND (a.platform = al.platform OR al.platform IS NULL)
            )
            WHERE al.chat_id = ? AND a.notified = 0
        """,
            (chat_id,),
        )
        results = cursor.fetchall()
        
        # 🔥 FILTRAR AQUÍ los resultados según los criterios de cada alerta
        filtered_results = []
        for row in results:
            (ad_id, title, price, url, platform, image_url, search_query, 
             description, condition, seller_username, seller_link,
             min_price, max_price, alert_condition) = row
            
            # Extraer precio numérico
            try:
                price_value = float(price.split()[0].replace(',', '.'))
            except (ValueError, IndexError, AttributeError):
                logger.warning(f"No se pudo extraer precio de: {price}")
                continue
            
            # ✅ Aplicar filtro de precio mínimo
            if min_price is not None and min_price > 0:
                if price_value < min_price:
                    continue
            
            # ✅ Aplicar filtro de precio máximo
            if max_price is not None and max_price > 0:
                if price_value > max_price:
                    continue
            
            # ✅ Aplicar filtro de condición (solo Wallapop)
            if alert_condition and alert_condition != "skip" and platform == "wallapop":
                condition_map = {
                    "new": ["Nuevo", "Como nuevo", "Sin abrir", "Sin estrenar"],
                    "good": ["Buen estado"],
                    "acceptable": ["En condiciones aceptables"],
                    "broken": ["Lo ha dado todo"],
                }
                
                allowed_conditions = condition_map.get(alert_condition, [])
                if condition not in allowed_conditions:
                    continue
            
            # Si pasa todos los filtros, añadir (sin los campos de alerta)
            filtered_results.append(
                (ad_id, title, price, url, platform, image_url, search_query, 
                 description, condition, seller_username, seller_link)
            )
        
        return filtered_results


def mark_ads_as_sent(ad_ids: list):
    """Marca una lista de anuncios como notificados."""
    if not ad_ids:
        return
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.executemany(
            "UPDATE ads SET notified = 1 WHERE id = ?", [(ad_id,) for ad_id in ad_ids]
        )
        conn.commit()


def get_ads_by_query(search_query, platform=None):
    """Obtiene anuncios de la base de datos para una búsqueda y plataforma específicas."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if platform:
            cursor.execute(
                """
                SELECT id, title, price, url, platform, search_query, image_url, created_at, notified, description, condition, seller_username, seller_link
                FROM ads
                WHERE search_query = ? AND platform = ?
            """,
                (search_query, platform),
            )
        else:
            cursor.execute(
                """
                SELECT id, title, price, url, platform, search_query, image_url, created_at, notified, description, condition, seller_username, seller_link
                FROM ads
                WHERE search_query = ?
            """,
                (search_query,),
            )
        return cursor.fetchall()


def remove_ads_by_query(search_query, platform=None):
    """Elimina anuncios de la base de datos para una búsqueda y plataforma específicas."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if platform:
            cursor.execute(
                "DELETE FROM ads WHERE search_query = ? AND platform = ?",
                (search_query, platform),
            )
            cursor.execute(
                "DELETE FROM periodic_searches WHERE search_query = ? AND platform = ?",
                (search_query, platform),
            )
        else:
            cursor.execute("DELETE FROM ads WHERE search_query = ?", (search_query,))
            cursor.execute(
                "DELETE FROM periodic_searches WHERE search_query = ?", (search_query,)
            )
        conn.commit()


def get_unique_search_queries():
    """Obtiene una lista de búsquedas únicas de la base de datos."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT search_query, platform FROM periodic_searches")
        return cursor.fetchall()


def add_periodic_search(search_query, platform=None, interval=3600):
    """Añade una búsqueda a la lista de búsquedas periódicas con intervalo personalizado."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT OR REPLACE INTO periodic_searches 
            (search_query, platform, interval, last_executed) 
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        """,
            (search_query, platform, interval),
        )
        conn.commit()


def update_last_executed(search_query, platform=None):
    """Actualiza el timestamp de la última ejecución."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if platform:
            cursor.execute(
                """
                UPDATE periodic_searches 
                SET last_executed = CURRENT_TIMESTAMP 
                WHERE search_query = ? AND platform = ?
            """,
                (search_query, platform),
            )
        else:
            cursor.execute(
                """
                UPDATE periodic_searches 
                SET last_executed = CURRENT_TIMESTAMP 
                WHERE search_query = ?
            """,
                (search_query,),
            )
        conn.commit()


def get_periodic_searches():
    """Obtiene todas las búsquedas periódicas."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT search_query, platform FROM periodic_searches")
        return cursor.fetchall()


def get_periodic_searches_due():
    """Obtiene todas las búsquedas periódicas que deben ejecutarse."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT search_query, platform, interval
            FROM periodic_searches
            WHERE last_executed IS NULL 
            OR datetime(last_executed, '+' || interval || ' seconds') <= datetime('now')
        """)
        return cursor.fetchall()


def add_alert(
    chat_id, search_query, platform=None, min_price=None, max_price=None, condition=None
):
    """Añade una alerta a la base de datos."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO alerts (chat_id, search_query, platform, min_price, max_price, condition) VALUES (?, ?, ?, ?, ?, ?)",
            (chat_id, search_query, platform, min_price, max_price, condition),
        )
        conn.commit()


def get_alerts():
    """Obtiene todas las alertas de la base de datos."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, chat_id, search_query, platform, min_price, max_price, condition FROM alerts"
        )
        return cursor.fetchall()


def get_alert_by_id(alert_id: int):
    """Obtiene una alerta por su ID."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, chat_id, search_query, platform, min_price, max_price, condition FROM alerts WHERE id = ?",
            (alert_id,),
        )
        return cursor.fetchone()


def get_alerts_by_chat_id(chat_id):
    """Obtiene todas las alertas de un chat específico."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, search_query, platform, min_price, max_price, condition FROM alerts WHERE chat_id = ?",
            (chat_id,),
        )
        return cursor.fetchall()


def remove_alert(alert_id):
    """Elimina una alerta de la base de datos."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM alerts WHERE id = ?", (alert_id,))
        conn.commit()


def remove_all_alerts_by_chat_id(chat_id):
    """Elimina todas las alertas de un chat específico."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM alerts WHERE chat_id = ?", (chat_id,))
        conn.commit()


if __name__ == "__main__":
    initialize_database()
