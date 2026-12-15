# Insumos que no vienen en el repositorio

El repositorio es público y solo trae el código. Los datos catastrales, las
tablas de valor y los modelos están en el Drive del proyecto; pida acceso al
equipo de catastro.

Las carpetas `input` y `Modelos` del Drive tienen **la misma estructura que el
proyecto**: se descargan y se ponen en la raíz, sobre las carpetas del mismo
nombre.

Las tablas de abajo sirven para verificar que no falte nada y que los tamaños
cuadren. Un parquet truncado no da error al copiarse: falla después, al
leerlo, con un mensaje sobre el formato que no deja ver que el problema fue la
descarga.

## Para correr el main

### `input/export_liq/`

`tabla_construccion.py` toma de aquí el predio y las construcciones;
reconoce cada archivo por su nombre.

| Archivo | Peso | Para qué |
|---|---|---|
| `20260804_export_predio_zhf_2026.parquet` | 60,1 MB | El predio, con la ZHF 2026 |
| `export_predio_20260717.parquet` | 49,4 MB | La ZHF anterior y las variables de los modelos |
| `construccion_convencional_20260715_100736.parquet` | 25,6 MB | Construcciones convencionales |
| `construccion_no_convencional_20260715_100736.parquet` | 1,6 MB | Construcciones no convencionales |
| `insumo_proyección_comuna_valor_terreno_20260930.parquet` | 8,9 MB | El terreno proyectado para el avalúo 2027 |

### `input/otros/`

| Archivo | Peso | Para qué |
|---|---|---|
| `ZHG_2024_2025.parquet` | 2,8 MB | Valor del suelo de los modelos (vigencias 2025 y 2026) |
| `modelo_uso28.txt` | 0,1 MB | Apoyo del modelo de uso 028 |
| `MARCADO_BAJA_PUNTAJE_RURAL_2026_FINAL.xlsx` | 6,7 MB | La marca INCONSISTENCIA_2023 (rural) y DETALLE_INCONSISTENCIA_2023 (METODO_2023 frente a METODO_2027), hoja MARCADO; la lee `src/inconsistencia_2023.py`. Sin él la marca sale vacía y la app la muestra deshabilitada |

### `input/tablas_de valor/`

| Carpeta o archivo | Para qué |
|---|---|
| `input/<V>/Consolidado_<fecha>.xlsx` | Las tablas de valor de cada versión (V1, V2…), tal como se entregan |
| `output/Tablas_Valor_Consolidado_<V>_<fecha>.xlsx` | El consolidado; si no está o es viejo, el paso 0 lo regenera |
| `HOMOLOGACION_Y_TABLAS_DE_VALOR_USOS_LADM_<fecha>.xlsx` | El libro de homologación con el que se arma la hoja USOS |
| `Entregas/` | Las entregas originales por familia; no las lee el main |

### `input/Reglas.xlsx`

La especificación de asignación de tabla.

### `Modelos/`

Los modelos de los usos que no van por tabla (apartamentos de 4 y más pisos,
comercio y oficinas en PH).

| Carpeta | Archivos |
|---|---|
| `Modelos/models_2026/` | `Modelo_Apartamentos_<modelo>_<fecha>.pkl` (vigencia 2027; se toma el más reciente) |
| `Modelos/models_2025/` | `modelo_gbr_M1.pkl`, `M3_RF_20251221.pkl`, `pipeline_M02_DIF_023.pkl`, `pipeline_M02_IGUAL_023.pkl` |
| `Modelos/models_2024/` | `21_12_2024_model_GBR_M1.pkl`, `21_12_2024_model_XGB_M3.pkl`, `M4_OFICINAS_20241227.pkl` |

Con todo eso en su sitio:

```
python src/main.py
```

## Vigencias 2025 y 2026 (reglas de los ejercicios 2024 y 2025)

Se liquidan sobre la misma base de hoy, desde el ejecutable (`Liquidador.exe`,
casillas de vigencias): no se necesita ningún export histórico. Con modelos
hace falta además `ZHG_2024_2025.parquet` en `input/otros/` y los `.pkl` de
`Modelos/`.

`python src/main.py --todas` corre los mismos escenarios desde la línea de
comandos; ahí `export_predio_2025.txt` en `input/export_liq/` es opcional:
solo afina el modelo de apartamentos de la familia 2024.

## Liquidación 2027

Además de lo de arriba, el export de predios de la liquidación 2027 de
Sistemas (con `ID_PREDIO` y `AVALPRED`): cada predio se aprueba si el avalúo
liquidado difiere menos de $1.000.

## Solo para la app

La app no necesita ningún insumo: lee los parquets anónimos de
`output/versiones/`, que sí vienen en el repositorio. La hoja Detalle, que
lleva identificadores, solo funciona donde esté
`COMPARACION_VIGENCIA_DETALLE.parquet`, es decir, en el equipo donde se corrió
el main.
