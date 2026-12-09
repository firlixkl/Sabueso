# Cambios

## 1.0 · diciembre de 2026

Primera versión completa de Sabueso, con licencia GNU AGPL v3.

**Personas**
- Búsqueda por **nombre y apellidos** con el buscador local SearXNG: web general, LinkedIn, boletines y BORME,
  documentos (PDF) y redes sociales, con variantes del nombre, modo estricto y búsquedas preparadas.
- **Alias** (Maigret, Sherlock, WhatsMyName), **correo** (Holehe, Filtraciones, Perfiles enlazados, Búsqueda web,
  h8mail, GHunt) y **teléfono** (PhoneInfoga, Búsqueda web, Ignorant).
- Búsqueda por **imagen**: metadatos EXIF sin red, huellas (SHA-256, MD5 y perceptual), señales de manipulación y
  búsqueda inversa opcional (Yandex, Bing, TinEye).

**Empresas**
- Búsqueda de **empresas**: BORME (cargos, constitución, capital…), directorios y CIF (con VIES), redes sociales,
  listas de sanciones (UE, ONU, OFAC) y OpenCorporates.
- Búsqueda por **dominio**: whois/RDAP, DNS y alojamiento, subdominios, correos y empleados (theHarvester,
  buscador, Hunter.io) con patrón de correo, web actual e histórico de Wayback.

**Investigación**
- Fichas con nivel de confianza, sellos VÁLIDO / DESCARTAR y pistas que se siguen a mano.
- Distinción entre *encontrado*, *no encontrado*, *no encontrado en lo consultado* y *no se pudo consultar*.
- Evidencias: fecha, huella SHA-256 y captura (o documento original) de cada ficha.
- **Grafo de relaciones** del caso (Cytoscape.js) con relaciones manuales y exportación a PNG.
- Informe PDF con portada, resumen, fichas, evidencias, relaciones y anexo técnico.
- Borrado real de casos e historial.

**Instalación**
- Linux: `./sabueso.sh instalar`, con modo automático o paso a paso, revisión previa del equipo y registro en
  `instalacion.log`.
- **Windows 10/11**: `sabueso.bat` (doble clic) sobre Docker Desktop, con las mismas órdenes que en Linux.
