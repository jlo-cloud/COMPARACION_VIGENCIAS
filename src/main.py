import time
import os
import pandas as pd
from datetime import datetime
import json
from tqdm import tqdm  # ✅ Barra de progreso

# Importar funciones modulares
from consolidar_tablas import (consolidar_tablas, consolidado_necesita_actualizacion,
                               tabla_valor_vigente)
from tabla_construccion import procesar_construcciones, cruces_const_predio, leer_cambios
from Liquidacion_tablas import tablas_liquidacion
from comparacion_vigencia import comparacion_vigencia
from control import crono, control  # tiempos y control de filas



# Barra de progreso en SEGUNDOS: cada paso avanza lo que tardo en la ultima
# corrida (output/tiempos_pasos.json), asi la barra y el "faltan" reflejan el
# tiempo real y no "1 de 6 pasos" (el paso 2 solo es casi la mitad). Mientras
# no haya una corrida guardada se usan los tiempos tipicos de noviembre 2026.
RUTA_TIEMPOS = os.path.join(".", "output", "tiempos_pasos.json")
TIEMPOS_TIPICOS = {"0": 1, "1": 10, "2": 95, "3": 45, "4": 90, "6": 75}
NOMBRE_PASO = {"0": "Paso 0 · tablas de valor", "1": "Paso 1 · cargar insumos",
               "2": "Paso 2 · homologar y pre", "3": "Paso 3 · liquidar tablas",
               "4": "Paso 4 · guardar y post", "6": "Paso 6 · comparar con 2026"}


def _tiempos_estimados():
    """Segundos por paso de la ultima corrida, o los tipicos."""
    try:
        with open(RUTA_TIEMPOS, encoding="utf-8") as f:
            guardados = json.load(f)
        return {k: max(float(guardados["pasos"].get(k, v)), 1.0)
                for k, v in TIEMPOS_TIPICOS.items()}, guardados.get("fecha", "")
    except Exception:
        return dict(TIEMPOS_TIPICOS), ""


def _guardar_tiempos(reales):
    if set(reales) >= set(TIEMPOS_TIPICOS):
        os.makedirs(os.path.dirname(RUTA_TIEMPOS), exist_ok=True)
        with open(RUTA_TIEMPOS, "w", encoding="utf-8") as f:
            json.dump({"fecha": datetime.now().strftime("%Y-%m-%d %H:%M"), "pasos": reales},
                      f, indent=2)


def main(liquidar_otras=None):
    if liquidar_otras is None:
        import sys as _sys
        liquidar_otras = "--todas" in _sys.argv[1:]

    inicio = time.time()
    crono.inicio("LIQUIDACION (main)")  # ⏱️

    pasos = [
        "Consolidar tablas de valor",
        "Generar base de construcciones y predios",
        "Cruzar construcciones con predios",
        "Aplicar tablas de liquidación",
        "Guardar resultados intermedios",
        "Comparar VM2 liquidación vs vigencia 2026"
    ]
    
    print("\n" + "="*60)
    print("=== INICIO DEL PROCESO DE LIQUIDACIÓN ===")
    print("="*60 + "\n")
    
    os.makedirs('./output', exist_ok=True)
    os.makedirs('./output/results', exist_ok=True)

    
    estimado, de_cuando = _tiempos_estimados()
    total_est = sum(estimado.values())
    print(f"⏳ Tiempo estimado: ~{total_est / 60:.1f} min "
          + (f"(según la corrida del {de_cuando})" if de_cuando else "(tiempos típicos)"))
    reales = {}
    marca_paso = [time.time()]

    def avanza(paso):
        """Cierra el paso: guarda su tiempo real y mueve la barra lo estimado."""
        reales[paso] = round(time.time() - marca_paso[0], 1)
        marca_paso[0] = time.time()
        pbar.update(estimado[paso])
        siguiente = [k for k in NOMBRE_PASO if k not in reales]
        pbar.set_description(NOMBRE_PASO[siguiente[0]] if siguiente else "Liquidación lista")

    with tqdm(total=round(total_est), desc=NOMBRE_PASO["0"], unit="s", ncols=110,
              bar_format="{desc:<28} {percentage:3.0f}%|{bar}| {elapsed} · faltan ~{remaining}") as pbar:
        
        print(f"\n{'='*60}")
        print(f"=== PASO 0: {pasos[0]} ===")
        print(f"{'='*60}")
        try:
            entrada_tablas, vigente, necesita_actualizar = consolidado_necesita_actualizacion()
            if necesita_actualizar:
                ruta_tablas = consolidar_tablas(entrada_tablas)
                print(f"✅ Tablas de valor consolidadas")
                print(f"   - {ruta_tablas}")
            elif vigente is not None:
                print("✅ Tablas de valor vigentes; no se requiere consolidar de nuevo")
                print(f"   - {vigente}")
            else:
                raise RuntimeError("No hay un consolidado de tablas vigente")
        except Exception as e:
            vigente = tabla_valor_vigente()
            print(f"⚠️ No se pudieron consolidar las tablas: {e}")
            if vigente is None:
                raise
            print(f"   Se sigue con el consolidado que ya estaba: {vigente.name}")
        avanza("0")
        crono.marca("PASO 0: consolidar tablas")  # ⏱️

        print(f"\n{'='*60}")
        print(f"=== PASO 1: {pasos[1]} ===")
        print(f"{'='*60}")
        try:
            df_predio, df_conv, df_noconv = procesar_construcciones()
            df_cambios = leer_cambios()
            
            if df_predio is None or df_conv is None or df_noconv is None:
                raise ValueError("Error: No se pudieron cargar todos los archivos necesarios")
            
            print(f"✅ Base de construcciones generada correctamente")
            print(f"   - Predios: {len(df_predio):,}")
            print(f"   - Construcciones convencionales: {len(df_conv):,}")
            print(f"   - Construcciones no convencionales: {len(df_noconv):,}")
            control.marca("entrada (insumos)", convencionales=df_conv,
                          no_convencionales=df_noconv)

            avanza("1")
            crono.marca("PASO 1: procesar_construcciones")  # ⏱️
        except Exception as e:
            print(f"❌ Error en generación de construcciones: {str(e)}")
            raise
        
        print(f"\n{'='*60}")
        print(f"=== PASO 2: {pasos[2]} ===")
        print(f"{'='*60}")
        try:
            df_const_predio_final = cruces_const_predio(df_predio, df_conv, df_noconv,
                                                         df_cambios)
            
            print(f"✅ Cruces realizados correctamente")
            print(f"   - Construcciones-Predio: {len(df_const_predio_final):,}")
            print(f"   - Predios únicos: {df_const_predio_final['ID_PREDIO'].nunique():,}")

            avanza("2")
            crono.marca("PASO 2: cruces_const_predio (homologacion+uso)")  # ⏱️
        except Exception as e:
            print(f"❌ Error en cruces: {str(e)}")
            raise
   
        print(f"\n{'='*60}")
        print(f"=== PASO 3: {pasos[3]} ===")
        print(f"{'='*60}")
        try:
            df_liquidacion = tablas_liquidacion(df_const_predio_final)
            
            print(f"✅ Tablas de liquidación aplicadas")
            print(f"   - Registros liquidados: {len(df_liquidacion):,}")
            print(f"   - Predios con liquidación: {df_liquidacion['ID_PREDIO'].nunique():,}")

            avanza("3")
            crono.marca("PASO 3: tablas_liquidacion (cola, ver 3.x)")  # ⏱️
        except Exception as e:
            print(f"❌ Error en tablas de liquidación: {str(e)}")
            raise
        
        print(f"\n{'='*60}")
        print(f"=== PASO 4: {pasos[4]} ===")
        print(f"{'='*60}")
        try:
            fecha_actual = datetime.now().strftime('%Y%m%d')
            
            from comparacion_vigencia import CONFIG as CONFIG_VIG
            archivo_parquet = CONFIG_VIG['parquet_liquidacion']
            os.makedirs(os.path.dirname(archivo_parquet), exist_ok=True)
            df_liquidacion.to_parquet(archivo_parquet, index=False)
            print(f"✅ Archivo parquet guardado: {archivo_parquet}")

            # La hoja USOS del consolidado: necesita la liquidacion, por eso va aqui.
            try:
                from hoja_usos import agregar_hoja_usos
                agregar_hoja_usos(df_liquidacion)
            except Exception as e:
                print(f"⚠️ No se pudo agregar la hoja USOS al consolidado: {e}")

            # Post-inconsistencias: lo que quedo en $ 0 y por que, urbano y rural.
            try:
                from post_inconsistencias import generar_reporte_post
                generar_reporte_post(df_liquidacion)
            except Exception as e:
                print(f"⚠️ No se pudo generar el reporte de post-inconsistencias: {e}")

            avanza("4")
            crono.marca("PASO 4: guardar parquet")  # ⏱️
        except Exception as e:
            print(f"❌ Error al guardar resultados intermedios: {str(e)}")
            raise


        print(f"\n{'='*60}")
        print(f"=== PASO 6: {pasos[5]} ===")
        print(f"{'='*60}")
        archivo_comparacion = None
        try:
            df_comparacion = comparacion_vigencia(df_liquidacion)
            archivo_comparacion = (f'./output/results/COMPARACION_VIGENCIA/'
                                   f'DETALLE_LIQUIDADOS_{CONFIG_VIG["version_tablas"]}_{fecha_actual}.xlsx')
            print(f"✅ Comparación contra la vigencia 2026 generada")
            print(f"   - Construcciones comparadas: {len(df_comparacion):,}")

            avanza("6")
            crono.marca("PASO 6: comparacion_vigencia")  # ⏱️
        except Exception as e:
            print(f"⚠️ La comparación con la vigencia no se pudo generar: {str(e)}")
            print(f"   (la liquidación SÍ quedó guardada; puede reintentar solo")
            print(f"    la comparación con: python src/comparacion_vigencia.py)")

        # PASO 7 (opcional): las otras vigencias sobre esta misma base
        if liquidar_otras:
            print(f"\n{'='*60}")
            print("=== PASO 7: Escenarios 2024 / 2025 sobre la misma base ===")
            print(f"{'='*60}")
            try:
                from escenarios import comparar
                comparar()
                crono.marca("PASO 7: escenarios 2024/2025")  # ⏱️
            except Exception as e:
                print(f"⚠️ Los escenarios no se pudieron generar: {str(e)}")
                print("   (la liquidación actual SÍ quedó guardada)")

        # PASO 8 (se prende con ACTIVO en aprobacion_liquidacion.py): aprobar
        # la liquidacion contra la tanda mas reciente de Sistemas.
        import aprobacion_liquidacion
        if aprobacion_liquidacion.ACTIVO:
            print(f"\n{'='*60}")
            print("=== PASO 8: Aprobación contra la tanda de Sistemas ===")
            print(f"{'='*60}")
            try:
                aprobacion_liquidacion.aprobar_tanda()
                crono.marca("PASO 8: aprobacion")  # ⏱️
            except Exception as e:
                print(f"⚠️ La aprobación no se pudo generar: {str(e)}")
                print("   (la liquidación SÍ quedó guardada; puede reintentar solo la")
                print("    aprobación con: python src/aprobacion_liquidacion.py)")
        else:
            print("\n   Aprobación contra Sistemas: APAGADA "
                  "(ACTIVO en src/aprobacion_liquidacion.py)")

    _guardar_tiempos(reales)

    # ============================================================
    # RESUMEN FINAL
    # ============================================================
    fin = time.time()
    tiempo_total = round(fin - inicio, 2)
    
    print(f"\n{'='*60}")
    print("=== RESUMEN DE EJECUCIÓN ===")
    print(f"{'='*60}")
    print(f"⏱️  Tiempo total de ejecución: {tiempo_total} segundos ({tiempo_total/60:.2f} minutos)")

    crono.resumen()  # ⏱️ desglose por paso y sub-bloque
    control.resumen()
    # Lo que se anuncia sale de LO QUE QUEDO EN DISCO, no de una lista escrita
    # a mano: una lista fija se desactualiza cuando se prende o apaga un
    # paso. Recorriendo las carpetas de salida y filtrando por fecha de
    # modificacion se imprime lo que ESTA corrida escribio, y la lista no se
    # puede volver a desactualizar cuando se prenda o apague un paso.
    carpetas_salida = [
        './input/tablas_de valor/output',   # PASO 0
        './output',                         # parquets, y output/results/ con los entregables
    ]
    generados = []
    for carpeta in carpetas_salida:
        for raiz, _, archivos in os.walk(carpeta):
            for nombre in archivos:
                if nombre.startswith('~$'):      # bloqueos que deja Excel
                    continue
                ruta = os.path.join(raiz, nombre)
                try:
                    if os.path.getmtime(ruta) >= inicio:
                        generados.append(ruta)
                except OSError:
                    pass

    print("")
    print("📁 Archivos generados:")
    if generados:
        for ruta in sorted(generados, key=os.path.getmtime):
            print(f"   - {ruta.replace(os.sep, '/')}")
    else:
        print("   (ninguno: revise los avisos de arriba)")
    
    print(f"\n✅ Proceso completado exitosamente.")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️ Proceso interrumpido por el usuario")
    except Exception as e:
        print(f"\n\n❌ Error fatal en la ejecución: {str(e)}")
        import traceback
        traceback.print_exc()