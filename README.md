# Nodo · Análisis de Sistemas de Potencia

Nodo se ejecuta en Windows y abre en el navegador una interfaz local para trabajar con sistemas eléctricos de potencia. La descarga incluye la interfaz, el motor de cálculo y casos de ejemplo.

**[Descargar Nodo-Portable.zip para Windows](https://github.com/smal2025/nodo-portable/releases/latest/download/Nodo-Portable.zip)**

## Instalación y primer uso

1. En Windows 10 (22H2) u 11 de 64 bits, instala [Python para Windows](https://www.python.org/downloads/windows/) si aún lo necesitas. El programa requiere Python 3.10 o posterior y recomienda 3.12. Marca **Add python.exe to PATH** durante la instalación.
2. Descarga el ZIP desde el enlace de arriba. En el Explorador de archivos, haz clic derecho en el ZIP y elige **Extraer todo**.
3. Abre la carpeta extraída `Nodo-Portable` y haz doble clic en **`iniciar_nodo.bat`**. Con conexión a internet, el lanzador instala las dependencias, prepara Ollama y descarga el modelo de visión `qwen2.5vl:3b` (3,2 GB) si falta. Espera hasta ver **Resolver con IA listo** en la consola.
4. Mantén abierta la consola mientras usas Nodo. Si el navegador no se abre, copia la dirección que aparece en la consola. Para detener el programa, pulsa **Ctrl+C** en esa ventana.

En los siguientes arranques, vuelve a abrir `iniciar_nodo.bat`. El lanzador reutiliza el modelo instalado. Si la descarga se interrumpe, cierra Nodo y vuelve a abrirlo para reintentar.

## Actualizar la primera entrega

Cierra Nodo y descarga el [parche de la segunda entrega](https://github.com/smal2025/nodo-portable/releases/download/entrega-2/Nodo-Parche-IA.zip). Extrae el **contenido** del ZIP dentro de la carpeta donde ya tienes `iniciar_nodo.bat`. Acepta reemplazar los archivos y vuelve a abrir el programa. El parche contiene solo el lanzador, el preparador de IA y las guías.
