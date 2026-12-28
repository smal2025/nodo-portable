# Nodo · Cómo instalar el programa en otro PC

Este programa es la web «Nodo» (Análisis de Sistemas de Potencia) con su API y el
motor de cálculo. El mismo proceso sirve la pantalla y los cálculos.

## 1. Qué necesita el otro PC

- Windows 10 u 11 de 64 bits.
- **Python 3.10 o superior** (recomendado 3.12). Descárgalo de https://www.python.org/downloads/
  y marca la casilla **«Add python.exe to PATH»** al instalar.
- Internet **solo la primera vez**, para que Python instale sus librerías
  (`fastapi`, `uvicorn`, `pydantic`, `reportlab`).
- Opcional, para la pestaña «Resolver con IA»: **Ollama** (https://ollama.com/download)
  con un modelo de visión:
  ```
  ollama pull qwen2.5vl:3b
  ```
  También puedes instalar `llama3.2-vision` para usarlo como alternativa.

## 2. Qué copiar

1. En este PC, ejecuta en PowerShell dentro de la carpeta del proyecto:
   ```
   powershell -NoProfile -ExecutionPolicy Bypass -File .\empaquetar.ps1
   ```
   Eso crea `entrega\Nodo-Portable\` y `entrega\Nodo-Portable.zip` (unos 10 MB).
2. Copia el ZIP (o la carpeta) al otro PC, por USB o por red.
3. Descomprímelo, por ejemplo en `C:\Nodo`.

No hace falta copiar `web\node_modules`, `web\src` ni `.venv_web`: el ZIP ya
trae la interfaz compilada (`web\dist`) y el motor compilado (`motor\build\motor_cli.exe`).

## 3. Primer arranque

1. Entra a la carpeta `Nodo-Portable` y haz doble clic en **`iniciar_nodo.bat`**.
2. La primera vez crea el entorno `.venv_web` e instala las librerías (1 a 3 minutos).
3. Se abre solo el navegador en `http://127.0.0.1:8000`.
4. Para cerrar el programa, cierra la ventana negra o pulsa `Ctrl+C`.

Opciones del lanzador (desde PowerShell):

```
.\iniciar_nodo.ps1 -SinNavegador     # no abre el navegador
.\iniciar_nodo.ps1 -Puerto 8010      # usa otro puerto si el 8000 está ocupado
```

## 4. Pestaña «Resolver con IA» (opcional)

1. Instala Ollama y ejecuta `ollama pull qwen2.5vl:3b`.
2. Mantén Ollama abierto (el icono de la barra de tareas sirve).
3. Si Ollama no responde, la pestaña lo avisa; el resto del programa funciona igual.

El análisis de una foto puede tardar entre 1 y 3 minutos en una PC sin tarjeta
gráfica potente. El tiempo total está limitado a 300 s por foto.

## 5. Dónde se guardan tus datos

- Proyectos creados en «Mis proyectos»: `Analisis_Sistemas_Potencia\datos\personalizado_*.json`.
- Ejercicios y lecciones del curso: `Analisis_Sistemas_Potencia\ejercicios\`.
- La carpeta se puede copiar completa de un PC a otro para llevar tus proyectos.

## 6. Si algo falla

- **«No se encontro Python»**: instala Python 3.12 y marca «Add python.exe to PATH»;
  cierra y abre de nuevo la ventana.
- **«Falta el motor de calculo»**: recompílalo en ese PC con:
  ```
  python -m pip install ziglang
  python motor\build.py
  ```
  (o usa CMake con Visual Studio, ver `motor\CMakeLists.txt`).
- **«Falta la interfaz compilada»**: en un PC con Node.js ejecuta `cd web`, `npm install`,
  `npm run build` y vuelve a copiar la carpeta `web\dist`.
- **Puerto ocupado**: el lanzador busca el siguiente puerto libre solo; mira la
  dirección que muestra en pantalla.
- **Instalar de nuevo las librerías**: borra la carpeta `.venv_web` y vuelve a abrir `iniciar_nodo.bat`.
