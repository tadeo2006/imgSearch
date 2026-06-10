#!/usr/bin/env python3
"""
Busca imagenes en internet para cada palabra de una transcripcion de audio
(archivo de texto) y las guarda organizadas en carpetas.

Estructura de salida:

    transcripcion_FECHA_HORA/
        0001_perro/
            perro_1.jpg
            perro_2.jpg
        0002_corre/
            corre_1.jpg
        0003_perro/          <- palabra repetida: imagenes DISTINTAS
            perro_3.jpg
            perro_4.jpg
        ...

- Una carpeta por cada palabra de la transcripcion.
- El numero al inicio de cada carpeta (0001, 0002, ...) mantiene el orden
  en que aparecen las palabras en el texto.
- Si una palabra se repite, se descargan imagenes DIFERENTES en cada caso.
- Cada ejecucion crea una carpeta nueva (con fecha/hora) para no mezclar.

Buscadores disponibles (--buscador):
    duckduckgo  -> usa la libreria ddgs (sin API key, resultados de Bing)
    google      -> usa icrawler (Google Imagenes, sin API key)
    bing        -> usa icrawler (Bing Imagenes, sin API key)

Al ejecutarlo se pregunta de forma interactiva (si no se pasa por flags):
    - que buscador usar,
    - si se omiten articulos/preposiciones y palabras comunes,
    - cuantas imagenes se quieren por palabra.

Uso:
    python buscar_imagenes.py transcripcion.txt
    python buscar_imagenes.py transcripcion.txt --buscador google --por-palabra 3
    python buscar_imagenes.py transcripcion.txt --buscador duckduckgo --omitir-comunes

Requisitos:
    pip install ddgs requests icrawler
"""

import argparse
import hashlib
import logging
import os
import re
import shutil
import sys
import tempfile
import unicodedata
from datetime import datetime

import requests


# Palabras muy comunes en espanol (articulos, preposiciones, conjunciones...)
# que normalmente no aportan una imagen util.
STOPWORDS = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "al",
    "a", "ante", "con", "contra", "para", "por", "segun", "sin", "so", "sobre",
    "tras", "y", "e", "o", "u", "que", "en", "se", "su", "sus", "le",
    "les", "lo", "me", "te", "nos", "es", "son", "fue", "ser", "era", "esta",
    "este", "esto", "estos", "estas", "mi", "tu", "yo", "si", "no", "ya", "muy",
    "mas", "como", "pero", "porque", "cuando", "donde",
    "hay", "ha", "han", "he", "ese", "esa", "esos", "esas",
}


def limpiar_nombre(texto: str) -> str:
    """Convierte una palabra en un nombre seguro para archivos/carpetas."""
    nfkd = unicodedata.normalize("NFKD", texto)
    sin_acentos = "".join(c for c in nfkd if not unicodedata.combining(c))
    seguro = re.sub(r"[^A-Za-z0-9_-]", "", sin_acentos)
    return seguro or "palabra"


def extraer_palabras(ruta_txt, min_letras, omitir_comunes):
    """Devuelve la lista de palabras del archivo, en orden de aparicion."""
    with open(ruta_txt, "r", encoding="utf-8", errors="ignore") as f:
        contenido = f.read()

    crudas = re.findall(r"[A-Za-zÁÉÍÓÚáéíóúÑñÜü]+", contenido)

    palabras = []
    for p in crudas:
        if len(p) < min_letras:
            continue
        if omitir_comunes and p.lower() in STOPWORDS:
            continue
        palabras.append(p)
    return palabras


def extension_desde_url(url: str) -> str:
    """Deduce la extension de la imagen a partir de la URL."""
    ruta = url.split("?")[0].lower()
    for ext in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"):
        if ruta.endswith(ext):
            return ext
    return ".jpg"


def hash_archivo(ruta) -> str:
    """md5 del contenido de un archivo (para detectar imagenes repetidas)."""
    h = hashlib.md5()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(8192), b""):
            h.update(bloque)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Buscadores
# ---------------------------------------------------------------------------

class BuscadorDuckDuckGo:
    """Buscador basado en la libreria ddgs (sin API key)."""

    def __init__(self, region="es-es"):
        try:
            from ddgs import DDGS
        except ImportError:
            try:
                from duckduckgo_search import DDGS
            except ImportError:
                print(
                    "Falta 'ddgs'. Instalalo con:\n"
                    "    pip install ddgs requests"
                )
                sys.exit(1)
        self._DDGS = DDGS
        self.region = region
        # Cache de URLs por palabra y cuantas ya intentamos descargar.
        self._cache = {}
        self._probadas = {}
        # Hashes ya guardados por palabra (para no repetir imagenes).
        self._vistos = {}

    def _buscar_urls(self, palabra, cantidad):
        try:
            with self._DDGS() as ddgs:
                resultados = list(
                    ddgs.images(palabra, region=self.region, max_results=cantidad)
                )
            return [r.get("image") for r in resultados if r.get("image")]
        except Exception as e:
            print(f"  [!] Error al buscar '{palabra}': {e}")
            return []

    def descargar(self, palabra, carpeta, nombre, cantidad, total_apariciones,
                  num_inicio):
        clave = palabra.lower()
        # En la primera aparicion buscamos suficientes URLs para TODAS las
        # apariciones de la palabra (asi cada repeticion usa imagenes distintas).
        if clave not in self._cache:
            necesarias = total_apariciones * cantidad
            self._cache[clave] = self._buscar_urls(palabra, necesarias + cantidad + 5)
            self._probadas[clave] = 0
            self._vistos[clave] = set()

        urls = self._cache[clave]
        vistos = self._vistos[clave]
        guardadas = 0
        while guardadas < cantidad and self._probadas[clave] < len(urls):
            url = urls[self._probadas[clave]]
            self._probadas[clave] += 1
            ext = extension_desde_url(url)
            num = num_inicio + guardadas
            destino = os.path.join(carpeta, f"{nombre}_{num}{ext}")
            if not _descargar_archivo(url, destino):
                continue
            # Evita guardar una imagen identica a otra ya bajada de esta palabra.
            firma = hash_archivo(destino)
            if firma in vistos:
                os.remove(destino)
                continue
            vistos.add(firma)
            print(f"  [ok] {os.path.basename(carpeta)}/{nombre}_{num}{ext}")
            guardadas += 1
        return guardadas


def _silenciar_errores_hilos():
    """
    icrawler corre su parser en un hilo aparte. Cuando un buscador (p. ej.
    Google) cambia su HTML y no devuelve resultados, ese hilo lanza un
    TypeError ('NoneType' object is not iterable) que ensucia la salida.
    Como nosotros ya lo manejamos (contando 0 imagenes), lo silenciamos.
    """
    import threading

    original = threading.excepthook

    def hook(args):
        if args.exc_type is TypeError and "is not iterable" in str(args.exc_value):
            return
        original(args)

    threading.excepthook = hook


class BuscadorICrawler:
    """Buscador basado en icrawler (Google o Bing Imagenes, sin API key)."""

    def __init__(self, motor="google"):
        try:
            from icrawler.builtin import GoogleImageCrawler, BingImageCrawler
        except ImportError:
            print(
                "Falta 'icrawler'. Instalalo con:\n"
                "    pip install icrawler"
            )
            sys.exit(1)
        _silenciar_errores_hilos()
        self._crawlers = {
            "google": GoogleImageCrawler,
            "bing": BingImageCrawler,
        }
        self.motor = motor
        # Si Google falla (su HTML cambia seguido), caemos a Bing y avisamos.
        self._fallback_avisado = False
        # Para palabras repetidas, recordamos cuantos resultados ya consumimos
        # para saltarlos (offset) y traer imagenes distintas.
        self._offset = {}
        # Hashes ya guardados por palabra (para no repetir imagenes).
        self._vistos = {}

    def _crawl_a_temp(self, palabra, a_pedir, offset):
        """Descarga a una carpeta temporal y devuelve (tmp, lista_de_archivos)."""
        tmp = tempfile.mkdtemp(prefix="icrawler_")
        Crawler = self._crawlers[self.motor]
        try:
            crawler = Crawler(
                storage={"root_dir": tmp},
                log_level=logging.CRITICAL,
                feeder_threads=1,
                parser_threads=1,
                downloader_threads=2,
            )
            try:
                crawler.crawl(keyword=palabra, max_num=a_pedir, offset=offset)
            except TypeError:
                crawler.crawl(keyword=palabra, max_num=a_pedir)
        except Exception as e:
            print(f"  [!] Error al buscar '{palabra}': {e}")
        archivos = sorted(
            f for f in os.listdir(tmp)
            if os.path.isfile(os.path.join(tmp, f))
        )
        return tmp, archivos

    def descargar(self, palabra, carpeta, nombre, cantidad, total_apariciones,
                  num_inicio):
        clave = palabra.lower()
        offset = self._offset.get(clave, 0)
        vistos = self._vistos.setdefault(clave, set())

        # Pedimos un margen extra: el offset de algunos motores se solapa y,
        # ademas, asi tenemos repuesto para descartar duplicados.
        a_pedir = cantidad + 4

        tmp, archivos = self._crawl_a_temp(palabra, a_pedir, offset)

        # Si Google no devolvio nada, caemos a Bing para todo el resto.
        if not archivos and self.motor == "google":
            shutil.rmtree(tmp, ignore_errors=True)
            self.motor = "bing"
            if not self._fallback_avisado:
                print(
                    "  [i] Google no devolvió resultados (cambió su web); "
                    "usando Bing a partir de ahora."
                )
                self._fallback_avisado = True
            tmp, archivos = self._crawl_a_temp(palabra, a_pedir, offset)

        # icrawler guarda los archivos con nombres tipo 000001.jpg; los
        # renombramos a nuestro esquema y los movemos a la carpeta de la palabra,
        # descartando los que sean identicos a alguno ya guardado.
        guardadas = 0
        for arch in archivos:
            if guardadas >= cantidad:
                break
            origen = os.path.join(tmp, arch)
            firma = hash_archivo(origen)
            if firma in vistos:
                continue
            vistos.add(firma)
            ext = os.path.splitext(arch)[1].lower() or ".jpg"
            num = num_inicio + guardadas
            destino = os.path.join(carpeta, f"{nombre}_{num}{ext}")
            shutil.move(origen, destino)
            print(f"  [ok] {os.path.basename(carpeta)}/{nombre}_{num}{ext}")
            guardadas += 1
        shutil.rmtree(tmp, ignore_errors=True)

        # Avanzamos el offset para la proxima aparicion de la palabra.
        self._offset[clave] = offset + len(archivos)
        return guardadas


def _descargar_archivo(url, destino, timeout=20) -> bool:
    """Descarga un archivo desde una URL. Devuelve True si tuvo exito."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
        )
    }
    try:
        resp = requests.get(url, headers=headers, timeout=timeout, stream=True)
        resp.raise_for_status()
        with open(destino, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        return os.path.getsize(destino) > 0
    except Exception:
        if os.path.exists(destino):
            os.remove(destino)
        return False


def crear_buscador(nombre, region):
    if nombre == "duckduckgo":
        return BuscadorDuckDuckGo(region=region)
    if nombre == "google":
        return BuscadorICrawler(motor="google")
    if nombre == "bing":
        return BuscadorICrawler(motor="bing")
    raise ValueError(f"Buscador desconocido: {nombre}")


# ---------------------------------------------------------------------------
# Preguntas interactivas
# ---------------------------------------------------------------------------

def preguntar_si_no(mensaje, por_defecto=True):
    sufijo = "[S/n]" if por_defecto else "[s/N]"
    while True:
        try:
            r = input(f"{mensaje} {sufijo}: ").strip().lower()
        except EOFError:
            return por_defecto
        if r == "":
            return por_defecto
        if r in ("s", "si", "sí", "y", "yes"):
            return True
        if r in ("n", "no"):
            return False
        print("  Respondé 's' o 'n'.")


def preguntar_numero(mensaje, por_defecto=1, minimo=1):
    while True:
        try:
            r = input(f"{mensaje} [{por_defecto}]: ").strip()
        except EOFError:
            return por_defecto
        if r == "":
            return por_defecto
        if r.isdigit() and int(r) >= minimo:
            return int(r)
        print(f"  Ingresá un número entero >= {minimo}.")


def preguntar_opcion(mensaje, opciones, por_defecto):
    """Pregunta para elegir una opcion de una lista."""
    print(mensaje)
    for i, (clave, desc) in enumerate(opciones, start=1):
        marca = " (por defecto)" if clave == por_defecto else ""
        print(f"  {i}) {desc}{marca}")
    while True:
        try:
            r = input("Elegí una opción: ").strip()
        except EOFError:
            return por_defecto
        if r == "":
            return por_defecto
        if r.isdigit() and 1 <= int(r) <= len(opciones):
            return opciones[int(r) - 1][0]
        # Tambien aceptamos escribir el nombre directamente.
        for clave, _ in opciones:
            if r.lower() == clave:
                return clave
        print("  Opción inválida.")


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Descarga imagenes de internet por cada palabra de una "
        "transcripcion, organizadas en carpetas por palabra."
    )
    parser.add_argument("archivo", help="Archivo de texto con la transcripcion")
    parser.add_argument(
        "--salida", default=".",
        help="Carpeta donde crear la carpeta de resultados (por defecto: actual)",
    )
    parser.add_argument(
        "--min-letras", type=int, default=2,
        help="Ignora palabras con menos de N letras (por defecto: 2)",
    )
    parser.add_argument(
        "--region", default="es-es",
        help="Region de busqueda (solo DuckDuckGo, por defecto: es-es)",
    )
    parser.add_argument(
        "--buscador", choices=["duckduckgo", "google", "bing"], default=None,
        help="Motor de busqueda a usar (evita la pregunta)",
    )
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument(
        "--omitir-comunes", dest="omitir", action="store_true", default=None,
        help="Omitir articulos, preposiciones y palabras comunes",
    )
    grupo.add_argument(
        "--incluir-todo", dest="omitir", action="store_false",
        help="Incluir todas las palabras (no omitir nada)",
    )
    parser.add_argument(
        "--por-palabra", type=int, default=None,
        help="Cuantas imagenes descargar por palabra (evita la pregunta)",
    )
    args = parser.parse_args()

    if not os.path.isfile(args.archivo):
        print(f"No existe el archivo: {args.archivo}")
        sys.exit(1)

    # --- Decisiones al momento de ejecutar -------------------------------
    buscador_nombre = args.buscador
    if buscador_nombre is None:
        buscador_nombre = preguntar_opcion(
            "\n¿Qué buscador querés usar?",
            [
                ("duckduckgo", "DuckDuckGo (ddgs) — sin configuración, estable"),
                ("bing", "Bing Imágenes (icrawler)"),
                ("google", "Google Imágenes (icrawler) — suele caer a Bing"),
            ],
            por_defecto="duckduckgo",
        )

    omitir_comunes = args.omitir
    if omitir_comunes is None:
        omitir_comunes = preguntar_si_no(
            "¿Omitir artículos, preposiciones y palabras comunes?",
            por_defecto=True,
        )

    por_palabra = args.por_palabra
    if por_palabra is None:
        if preguntar_si_no(
            "¿Querés más de una imagen por palabra?", por_defecto=False
        ):
            por_palabra = preguntar_numero(
                "¿Cuántas imágenes por palabra?", por_defecto=2
            )
        else:
            por_palabra = 1
    por_palabra = max(1, por_palabra)
    # ---------------------------------------------------------------------

    palabras = extraer_palabras(args.archivo, args.min_letras, omitir_comunes)
    if not palabras:
        print("No se encontraron palabras utiles en el archivo.")
        sys.exit(1)

    apariciones = {}
    for p in palabras:
        apariciones[p.lower()] = apariciones.get(p.lower(), 0) + 1

    buscador = crear_buscador(buscador_nombre, args.region)

    nombre_txt = limpiar_nombre(os.path.splitext(os.path.basename(args.archivo))[0])
    sello = datetime.now().strftime("%Y%m%d_%H%M%S")
    carpeta_base = os.path.join(args.salida, f"{nombre_txt}_{sello}")
    os.makedirs(carpeta_base, exist_ok=True)

    print(f"\nArchivo:            {args.archivo}")
    print(f"Buscador:           {buscador_nombre}")
    print(f"Palabras:           {len(palabras)}")
    print(f"Imágenes/palabra:   {por_palabra}")
    print(f"Omitir comunes:     {'sí' if omitir_comunes else 'no'}")
    print(f"Carpeta:            {carpeta_base}\n")

    # Cuantas imagenes ya se guardaron por palabra (para numerarlas en orden).
    guardadas_total = {}
    total_imgs = 0

    for i, palabra in enumerate(palabras, start=1):
        clave = palabra.lower()
        nombre = limpiar_nombre(palabra)
        print(f"[{i}/{len(palabras)}] {palabra}")

        carpeta_palabra = os.path.join(carpeta_base, f"{i:04d}_{nombre}")
        os.makedirs(carpeta_palabra, exist_ok=True)

        num_inicio = guardadas_total.get(clave, 0) + 1
        guardadas = buscador.descargar(
            palabra, carpeta_palabra, nombre, por_palabra,
            apariciones[clave], num_inicio,
        )
        guardadas_total[clave] = guardadas_total.get(clave, 0) + guardadas
        total_imgs += guardadas

        if guardadas == 0:
            print(f"  [!] No se pudo descargar ninguna imagen para '{palabra}'")
        elif guardadas < por_palabra:
            print(
                f"  [!] Solo se consiguieron {guardadas}/{por_palabra} "
                f"imágenes para '{palabra}'"
            )

    print(f"\nListo. {total_imgs} imágenes guardadas en:\n{carpeta_base}")


if __name__ == "__main__":
    main()
