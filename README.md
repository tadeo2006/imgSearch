# imgSearch

Herramienta en Python que, a partir de un archivo de texto (por ejemplo, la
transcripción de un audio), busca imágenes en internet **palabra por palabra**
y las guarda organizadas en carpetas.

## Qué hace

- Lee un archivo `.txt` y recorre sus palabras **en orden**.
- Por cada palabra crea una carpeta numerada (`0001_perro`, `0002_corre`, ...)
  para mantener el orden de la transcripción.
- Descarga una o varias imágenes por palabra (vos elegís cuántas).
- Si una palabra se repite, descarga imágenes **diferentes** en cada aparición
  (deduplicación por contenido).
- Cada ejecución crea una carpeta nueva con el nombre del `.txt` + fecha/hora,
  para no mezclar resultados.

### Ejemplo de salida

```
ejemplo_20260609_142145/
├── 0001_perro/   →  perro_1.jpg, perro_2.jpg
├── 0002_corre/   →  corre_1.jpg
├── 0003_perro/   →  perro_3.jpg, perro_4.jpg   ← imágenes distintas
└── 0004_gato/    →  gato_1.jpg
```

## Buscadores disponibles

| Motor        | Flag                     | Notas                                         |
|--------------|--------------------------|-----------------------------------------------|
| DuckDuckGo   | `--buscador duckduckgo`  | Sin configuración, estable. Por defecto.      |
| Bing         | `--buscador bing`        | Vía icrawler. Funciona bien.                  |
| Google       | `--buscador google`      | Vía icrawler. Hoy cae automáticamente a Bing. |

## Instalación

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Uso

```bash
# Modo interactivo (pregunta buscador, si omitir palabras comunes y cuántas imágenes)
python buscar_imagenes.py ejemplo.txt

# Directo por flags
python buscar_imagenes.py ejemplo.txt --buscador bing --por-palabra 3
python buscar_imagenes.py ejemplo.txt --buscador duckduckgo --incluir-todo
```

### Opciones

| Flag                | Descripción                                              |
|---------------------|----------------------------------------------------------|
| `--buscador`        | `duckduckgo`, `bing` o `google`.                         |
| `--por-palabra N`   | Cuántas imágenes descargar por palabra.                  |
| `--omitir-comunes`  | Omitir artículos, preposiciones y palabras comunes.      |
| `--incluir-todo`    | Incluir todas las palabras.                              |
| `--min-letras N`    | Ignorar palabras con menos de N letras.                  |
| `--salida RUTA`     | Carpeta donde crear los resultados.                      |
| `--region`          | Región de búsqueda (solo DuckDuckGo, por defecto es-es). |

## Requisitos

- Python 3.8+
- Dependencias en `requirements.txt` (`ddgs`, `requests`, `icrawler`).
