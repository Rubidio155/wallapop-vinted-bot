# scripts/utils.py
import gc
import io
import logging
import os
import random
import time
import warnings

import psutil

warnings.filterwarnings("ignore")

import matplotlib as mpl

mpl.use("Agg")
from datetime import datetime

import matplotlib.pyplot as plt
from pandas import DataFrame, to_datetime, to_numeric

# Configuración de logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Añadir al principio de utils.py, después de los imports existentes


class VintedBlockedException(Exception):
    """Excepción cuando Vinted bloquea las peticiones."""


# Configuración global de estilos
CURRENT_STYLE = "corp"
AVAILABLE_STYLES = {
    "light": {
        "name": "Claro",
        "matplotlib_style": "default",
        "colors": [
            "#1f77b4",
            "#ff7f0e",
            "#2ca02c",
            "#d62728",
            "#9467bd",
            "#8c564b",
            "#e377c2",
        ],
        "grid_alpha": 0.3,
        "background": "white",
        "text_color": "black",
        "description": "Estilo clásico y limpio",
    },
    "dark": {
        "name": "Oscuro",
        "matplotlib_style": "dark_background",
        "colors": [
            "#00D4FF",
            "#FF6B6B",
            "#51CF66",
            "#FFD43B",
            "#DA77F2",
            "#FF9F43",
            "#54A0FF",
        ],
        "grid_alpha": 0.25,
        "background": "#1a1a1a",
        "text_color": "#ffffff",
        "description": "Diseño oscuro elegante que reduce la fatiga visual",
    },
    "corp": {
        "name": "Corporativo",
        "matplotlib_style": "seaborn-v0_8-whitegrid",
        "colors": [
            "#7ac000",
            "#d4b3d5",
            "#333f48",
            "#f5576c",
            "#4facfe",
            "#00f2fe",
            "#43e97b",
        ],
        "grid_alpha": 0.15,
        "background": "#fafbfc",
        "text_color": "#2d3748",
        "title_color": "#1a202c",
        "tick_color": "#4a5568",
        "description": "Estilo moderno con los colores de Codere",
    },
}

CURRENCIES = {
    "EUR": "€",
    "USD": "$",
    "GBP": "£",
    "JPY": "¥",
    "CNY": "¥",
    "INR": "₹",
    "RUB": "₽",
    "KRW": "₩",
    "TRY": "₺",
    "BRL": "R$",
    "ZAR": "R",
    # Añadir más monedas si es necesario
}


def set_plot_style(style_name: str = "corp"):
    """Configura el estilo global para las gráficas."""
    global CURRENT_STYLE

    if style_name not in AVAILABLE_STYLES:
        logger.warning(f"Estilo '{style_name}' no encontrado. Usando 'corp'")
        style_name = "corp"

    CURRENT_STYLE = style_name
    style_config = AVAILABLE_STYLES[style_name]

    # Aplicar estilo de matplotlib
    try:
        if style_config["matplotlib_style"] == "seaborn-v0_8":
            # Para compatibilidad con versiones más recientes
            try:
                plt.style.use("seaborn-v0_8")
            except:
                plt.style.use("seaborn")
        else:
            plt.style.use(style_config["matplotlib_style"])
    except:
        plt.style.use("corp")

    # Configurar parámetros adicionales
    plt.rcParams.update(
        {
            "axes.facecolor": style_config["background"],
            "figure.facecolor": style_config["background"],
            "text.color": style_config["text_color"],
            "axes.labelcolor": style_config["text_color"],
            "xtick.color": style_config["text_color"],
            "ytick.color": style_config["text_color"],
            "axes.edgecolor": style_config["text_color"],
            "axes.prop_cycle": plt.cycler("color", style_config["colors"]),
        }
    )

    logger.info(f"Estilo cambiado a: {style_config['name']}")


def get_current_style_config():
    """Obtiene la configuración del estilo actual."""
    return AVAILABLE_STYLES.get(CURRENT_STYLE, AVAILABLE_STYLES["corp"])


def cleanup_dataframe(*dataframes):
    """Limpia uno o varios DataFrames de memoria"""
    for df in dataframes:
        if df is not None:
            del df
    gc.collect()


def force_memory_cleanup():
    """Fuerza la limpieza de memoria"""
    gc.collect()
    gc.collect()  # Llamar dos veces es más efectivo
    gc.collect()


def get_memory_usage():
    """Obtiene el uso actual de memoria del proceso"""
    process = psutil.Process(os.getpid())
    return process.memory_info().rss / 1024 / 1024  # En MB


def optimize_dataframe_memory(df):
    """Optimiza los tipos de datos del DataFrame para reducir memoria"""
    if df is None or df.empty:
        return df

    original_memory = df.memory_usage(deep=True).sum()

    for col in df.columns:
        col_type = df[col].dtype

        if col_type == "float64":
            df[col] = df[col].astype("float32")
        elif col_type == "int64":
            df[col] = df[col].astype("int32")
        elif col_type == "object":
            # Para strings con pocos valores únicos, usar categorical
            if df[col].nunique() / len(df) < 0.5:
                df[col] = df[col].astype("category")

    new_memory = df.memory_usage(deep=True).sum()
    logger.info(
        f"Memoria reducida de {original_memory / 1024:.4f}kb a {new_memory / 1024:.4f}kb"
    )

    return df

def log_all_wallapop_conditions(ads):
    """Registra todas las condiciones únicas encontradas en Wallapop."""
    conditions = set()
    for ad in ads:
        if ad.get("platform") == "wallapop" and ad.get("condition"):
            conditions.add(ad.get("condition"))
    
    if conditions:
        logger.info(f"🔍 Condiciones de Wallapop encontradas: {sorted(conditions)}")
    return conditions

from pyVinted import Vinted
from wallapy import WallaPyClient


def search_vinted(query: str, retry_count: int = 3):
    """Busca artículos en Vinted y filtra los resultados por título."""
    for attempt in range(retry_count):
        try:
            # Crear una nueva instancia de Vinted para cada búsqueda (nueva sesión)
            vinted = Vinted()

            # Añadir un pequeño delay aleatorio para evitar detección
            if attempt > 0:
                time.sleep(random.uniform(2, 5))

            search_url = f"https://www.vinted.es/catalog/items?search_text={query}&order=relevance"

            results = []
            ITEMS_PER_PAGE = 120

            items = vinted.items.search(search_url, ITEMS_PER_PAGE, page=1)
            if not items:
                return []

            search_keywords = {word.lower() for word in query.split()}

            for item in items:
                item_title_lower = item.title.lower()
                if all(keyword in item_title_lower for keyword in search_keywords):
                    price = float(item.price)
                    currency = CURRENCIES.get(item.currency, "")
                    image_url = None
                    if hasattr(item, "photo") and item.photo:
                        if hasattr(item.photo, "url"):
                            image_url = item.photo.url
                        else:
                            image_url = str(item.photo)

                    results.append(
                        {
                            "title": item.title,
                            "price": f"{price:.2f} {currency}",
                            "url": item.url,
                            "platform": "vinted",
                            "image_url": image_url,
                        }
                    )

            logger.info(
                f"Vinted: Encontrados {len(results)} resultados relevantes para '{query}'"
            )
            return results

        except Exception as e:
            error_str = str(e)
            if "401" in error_str or "Unauthorized" in error_str:
                logger.warning(
                    f"⚠️ Vinted bloqueó la petición (intento {attempt + 1}/{retry_count}): {e}"
                )
                if attempt < retry_count - 1:
                    time.sleep(random.uniform(5, 10))
                    continue
                logger.error(f"❌ VINTED BLOQUEADO después de {retry_count} intentos")
                # Lanzar excepción específica para que se pueda capturar
                raise VintedBlockedException(
                    "⛔ Vinted ha bloqueado las peticiones. "
                    "Por favor, reinicia el bot y aumenta el intervalo de búsquedas a mínimo 5 minutos."
                )
            logger.error(f"Error buscando en Vinted: {e}")
            return []

    return []


async def search_wallapop(query: str, verbose: int = 0):
    """Busca artículos en Wallapop y filtra los resultados por título."""
    wallapop = WallaPyClient()
    results = []
    try:
        items = await wallapop.check_wallapop(product_name=query, max_total_items=150)

        search_keywords = {word.lower() for word in query.split()}

        for item in items:
            item_title_lower = item.get("title", "").lower()
            if all(keyword in item_title_lower for keyword in search_keywords):
                price = float(item.get("price", 0))
                currency = CURRENCIES.get(item.get("currency"), "")
                condition = (
                    item.get("product_details", {}).get("condition", {}).get("text")
                )
                seller_info = item.get("user_info", {})
                results.append(
                    {
                        "title": item.get("title"),
                        "price": f"{price} {currency}",
                        "url": item.get("link"),
                        "platform": "wallapop",
                        "image_url": item.get("main_image"),
                        "description": item.get("description"),
                        "condition": condition,
                        "seller_username": seller_info.get("username"),
                        "seller_link": seller_info.get("link"),
                    }
                )

    except Exception as e:
        logger.error(f"Error buscando en Wallapop: {e}")

    logger.info(
        f"Wallapop: Encontrados {len(results)} resultados relevantes para '{query}'"
    )
    return results


def generate_stats_image(ads, query):
    """Genera una imagen con estadísticas de una búsqueda."""
    if not ads:
        return None, None

    df = DataFrame(ads)
    df.columns = [
        "id",
        "title",
        "price",
        "url",
        "platform",
        "search_query",
        "image_url",
        "created_at",
        "notified",
        "description",
        "condition",
        "seller_username",
        "seller_link",
    ]
    df["created_at"] = to_datetime(df["created_at"])

    # Limpiar y convertir la columna de precios a numérica
    df["price"] = (
        df["price"]
        .astype(str)
        .str.replace(r"[^\d.,]", "", regex=True)
        .str.replace(",", ".", regex=False)
    )
    df["price"] = to_numeric(df["price"], errors="coerce")
    df.dropna(subset=["price"], inplace=True)

    stats_text = ""
    prices = []
    labels = []
    colors = []
    for platform, group in df.groupby("platform"):
        stats_text += f"<b>{platform.capitalize()}</b>\n"
        stats_text += f"  - Número de artículos: {len(group)}\n"
        stats_text += f"  - Precio promedio: {group['price'].mean():.2f}€\n"
        stats_text += f"  - Rango de precios: {group['price'].min():.2f}€ - {group['price'].max():.2f}€\n"
        prices.append(group["price"])
        labels.append(platform)
        colors.append({"vinted": "#1f77b4", "wallapop": "#ff7f0e"}.get(platform))

    # Generar gráfica: Dibujar histogramas separados para cada plataforma
    num_platforms = len(prices)
    if num_platforms == 0:
        return "No data to display", None

    fig, axes = plt.subplots(
        num_platforms, 1, figsize=(8, num_platforms * 4), sharex=True
    )

    if num_platforms == 1:
        axes = [axes]

    fig.suptitle(f'Distribución de precios para "{query}"', fontsize=16)

    for i in range(num_platforms):
        ax = axes[i]
        platform_name = labels[i].capitalize()

        ax.hist(prices[i], bins=20, alpha=0.7, color=colors[i])
        ax.set_title(f"Plataforma: {platform_name}")
        ax.set_ylabel("Número de anuncios")
        ax.grid(True, linestyle="--", alpha=0.6)

    axes[-1].set_xlabel("Precio (€)")

    plt.tight_layout(rect=[0, 0.03, 1, 0.95])

    # Guardar la imagen en un buffer
    buf = io.BytesIO()
    plt.savefig(buf, format="png")
    buf.seek(0)

    return stats_text, buf


import pandas as pd


def export_to_excel(ads, query):
    """Exporta los datos de una búsqueda a un archivo .xlsx."""
    if not ads:
        return None

    df = DataFrame(ads)
    df.columns = [
        "id",
        "title",
        "price",
        "url",
        "platform",
        "search_query",
        "image_url",
        "created_at",
        "notified",
        "description",
        "condition",
        "seller_username",
        "seller_link",
    ]
    df["created_at"] = to_datetime(df["created_at"])

    output = io.BytesIO()
    writer = pd.ExcelWriter(output, engine="xlsxwriter")
    df.to_excel(writer, index=False, sheet_name="Resultados")
    writer.close()
    output.seek(0)

    return output
