# Instalar y actualizar Nodo en Windows

## Antes de empezar

Usa Windows 10 (22H2) u 11 de 64 bits y Python 3.10 o posterior. Se recomienda Python 3.12. Durante la instalación de Python, marca **Add python.exe to PATH**. El primer arranque necesita internet y espacio para el instalador temporal, Ollama y el modelo. Ollama indica al menos 4 GB para el programa y el modelo ocupa otros 3,2 GB. [Requisitos de Ollama](https://docs.ollama.com/windows) · [Ficha del modelo](https://ollama.com/library/qwen2.5vl:3b)

## Instalación nueva

1. Descarga [Nodo-Portable.zip](https://github.com/smal2025/nodo-portable/releases/latest/download/Nodo-Portable.zip) desde tu cuenta de GitHub con acceso al repositorio.
2. En el Explorador, haz clic derecho sobre el ZIP y elige **Extraer todo**.
3. Abre la carpeta extraída y ejecuta **`iniciar_nodo.bat`**. Deja la consola abierta. La primera vez instala las librerías de Python. Si hace falta, descarga e instala Ollama desde su sitio oficial y solicita el modelo de visión **`qwen2.5vl:3b`**. La consola muestra el progreso del modelo.
4. Cuando veas **Resolver con IA listo**, espera a que se abra Nodo en tu navegador. En la pestaña **Resolver con IA**, sube una foto legible del ejercicio. El modelo lee los datos de la imagen y el motor de Nodo calcula la solución.
5. Para detener Nodo, pulsa **Ctrl+C** en la consola. En los siguientes arranques, abre el mismo archivo BAT.

## Si ya usas la primera entrega

1. Cierra Nodo y descarga [Nodo-Parche-IA.zip](https://github.com/smal2025/nodo-portable/releases/download/entrega-2/Nodo-Parche-IA.zip).
2. Extrae el contenido directamente en la carpeta donde ya está `iniciar_nodo.bat`. Si usas **Extraer todo**, selecciona esa carpeta como destino. Acepta el reemplazo de archivos.
3. Abre `iniciar_nodo.bat` para aplicar la preparación automática. Tus proyectos siguen en `Analisis_Sistemas_Potencia\datos\personalizado_*.json`.

## Si algo falla

- **Descarga interrumpida**. Comprueba la conexión y el espacio libre, cierra Nodo y abre otra vez el BAT. Ollama reutiliza los archivos del modelo que ya descargó.
- **El navegador no se abre**. Copia la dirección local que muestra la consola. Nodo busca un puerto disponible a partir de 8000.
- **Python no se encuentra**. Instala Python con la opción de añadirlo al PATH y vuelve a abrir el BAT.
- **Servidor de IA personalizado**. Si has definido `OLLAMA_URL` con un servidor remoto, Nodo usará el servicio y los modelos de ese servidor. La preparación automática se aplica al servicio local. Si has configurado otro modelo con `IA_MODELO_VISION`, ese será el que se prepare.

Desde PowerShell puedes usar `.\iniciar_nodo.ps1 -SinNavegador` para abrir solo el servidor, o `.\iniciar_nodo.ps1 -Puerto 8010` para elegir el puerto inicial.
