# Resell Bot 3

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](https://www.python.org/)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)

Un bot de Telegram avanzado para monitorizar, recibir alertas y analizar datos de anuncios en **Vinted** y **Wallapop**.

## Sobre este Proyecto

Este bot ofrece dos modos de funcionamiento principales para ayudarte a encontrar las mejores ofertas:

1.  **Alertas en Tiempo Real**: Configura alertas para búsquedas específicas y recibe notificaciones instantáneas tan pronto como se publique un nuevo anuncio que coincida con tus criterios (incluyendo filtros de precio).
2.  **Análisis de Datos**: Guarda un "snapshot" completo de los resultados de una búsqueda en un momento dado. El bot monitorizará esta búsqueda a lo largo del tiempo, permitiéndote generar estadísticas, ver la evolución de precios y exportar todos los datos a un archivo Excel para un análisis más profundo.

Utiliza las librerías `pyvinted` y `wallapy` para comunicarse directamente con las plataformas.

## Cómo Funciona (Detalles Técnicos)

El bot opera mediante un sistema de tres hilos concurrentes que se ejecutan en segundo plano, lo que le permite buscar, encontrar y notificar de manera eficiente.

1.  **Hilo Buscador de Alertas (`run_alert_finder`)**: Este es el motor principal. Se ejecuta a una alta frecuencia (configurable, por defecto cada 60 segundos). Su trabajo es:
    *   Revisar todas las alertas activas creadas por los usuarios con `/alert`.
    *   Realizar búsquedas en Vinted y Wallapop para cada alerta.
    *   Guardar cualquier anuncio nuevo que encuentre en la tabla `ads` de la base de datos con el estado `notified = 0`.

2.  **Hilo Emisor de Notificaciones (`run_notification_sender`)**: Este hilo se encarga de la comunicación contigo. Se ejecuta a una frecuencia más baja (configurable, por defecto cada 15 minutos) para no saturar al usuario.
    *   Busca en la base de datos anuncios con `notified = 0` para cada usuario.
    *   Agrupa los anuncios encontrados y los envía como un único mensaje de notificación.
    *   Una vez enviados, actualiza los anuncios a `notified = 1` para no volver a enviarlos.

3.  **Hilo de Búsquedas Periódicas (`run_periodic_searches`)**: Este hilo gestiona las búsquedas guardadas con `/save`. Se ejecuta cada 5 minutos para actualizar los datos históricos que se usan en los comandos `/stats` y `/export`.

Todo se gestiona a través de una base de datos **SQLite** (`resell_data.db`) que persiste la información de usuarios, alertas, búsquedas y anuncios.

## Cómo Empezar

Sigue estas instrucciones para poner en marcha tu propia instancia del bot.

### 1. Crear un Bot de Telegram

Necesitarás un token de API de Telegram.

1.  Busca en Telegram al bot `BotFather`.
2.  Usa el comando `/newbot` y sigue las instrucciones.
3.  Guarda de forma segura el **token de acceso** que te proporcionará.

### 2. Instalación del Proyecto

**Requisitos Previos:**
*   Python 3.12 o superior.
*   `uv` (gestor de paquetes, `pip install uv`).

**Pasos de instalación:**

1.  **Clona el repositorio:** `git clone https://github.com/Rubidio155/wallapop-vinted-bot.git && cd wallapop-vinted-bot`
2.  **Instala dependencias:** `uv sync`
3.  **Configura el token:** Crea un archivo `.env` en la raíz del proyecto y añade tu token:
    ```env
    TELEGRAM_BOT_TOKEN="TU_TOKEN_DE_TELEGRAM_AQUI"
    ```

### 3. Ejecutar el Bot

Una vez completada la instalación, inicia el bot:

```bash
uv run python telegram_bot.py
```

El bot inicializará la base de datos y comenzará a funcionar.

## Cómo Usar el Bot

### Alertas en Tiempo Real

Para recibir notificaciones de nuevos productos.

-   `/alert <búsqueda> [plataforma]`
    Crea una alerta que te notificará de nuevos anuncios. La plataforma puede ser `vinted` o `wallapop`. Si no se especifica, buscará en ambas.
    *Ejemplo:* `/alert zapatillas nike 42`

-   `/alert <búsqueda> --filter`
    Igual que el anterior, pero el bot te preguntará por un precio mínimo y máximo para filtrar los resultados.

-   `/stop [id_alerta|all]`
    Muestra un menú para detener una alerta específica o todas a la vez.

-   `/config`
    Permite ajustar los intervalos (en segundos) con los que el bot busca nuevos anuncios y envía las notificaciones.

### Análisis de Datos

Para guardar, analizar y exportar datos de búsquedas completas.

-   `/save <búsqueda> [plataforma] [--interval=segundos]`
    Guarda todos los anuncios actuales para una búsqueda y la añade a una lista de monitorización para análisis estadístico. El intervalo de actualización se puede personalizar.
    *Ejemplo:* `/save iphone 15 pro --interval=3600`

-   `/stats`
    Muestra un menú de tus búsquedas guardadas. Al seleccionar una, genera una imagen con la distribución de precios y otras estadísticas.

-   `/export`
    Muestra un menú para exportar todos los datos de una búsqueda guardada a un archivo `.xlsx`.

-   `/remove [all]`
    Muestra un menú para eliminar una búsqueda guardada y todos sus datos asociados.

## Dependencias Clave

-   `python-telegram-bot`: Framework para la creación del bot.
-   `pyvinted`: API no oficial para interactuar con Vinted.
-   `wallapy`: API no oficial para interactuar con Wallapop.
-   `pandas`, `matplotlib`, `seaborn`: Para el análisis de datos y la generación de gráficos.
-   `xlsxwriter`: Para la exportación de datos a formato Excel.

## Estructura del Proyecto

```
./wallapop-vinted-bot/
├───.env                  # Archivo para variables de entorno (TOKEN)
├───pyproject.toml        # Dependencias y configuración del proyecto
├───resell_data.db        # Base de datos SQLite
├───telegram_bot.py       # Punto de entrada: inicia el bot y los hilos de fondo
├───assets/
│   └───logo.png
└───scripts/
    ├───alert_system.py     # Lógica para buscar anuncios y enviar notificaciones (/alert)
    ├───periodic_search.py  # Lógica para las búsquedas de análisis (/save)
    ├───telegram_commands.py# Define todos los comandos del bot y sus manejadores
    ├───database.py         # Abstracción para interactuar con la base de datos SQLite
    └───utils.py            # Funciones de utilidad (búsquedas, gráficos, exportación)
```


## Licencia

Este proyecto está bajo la Licencia MIT. Consulta el archivo [LICENSE](LICENSE) para más detalles.