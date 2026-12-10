# Carga el modelo estrella de SQLite a MySQL real; sin servidor, avisa y sigue
import os
import sqlite3

TABLAS = ["dim_stations", "dim_pois", "dim_roads", "dim_time",
          "fact_readings", "fact_events", "bridge_stations_pois"]
LOTE = 1000
# SQLite guarda ISO 8601 con T y Z; MySQL DATETIME espera "YYYY-MM-DD HH:MM:SS"
FECHAS_MYSQL = {"fact_readings": {"timestamp"},
                "fact_events": {"started_at", "resolved_at"}}


# Lee la configuración MySQL del entorno con los defaults de docker-compose
def config_mysql():
    return {"host": os.getenv("MYSQL_HOST", "localhost"),
            "port": int(os.getenv("MYSQL_PORT", "3306")),
            "user": os.getenv("MYSQL_USER", "root"),
            "password": os.getenv("MYSQL_PASSWORD", "aruba"),
            "database": os.getenv("MYSQL_DB", "aruba")}


# Conecta al servidor sin exigir que la base exista todavía
def conectar(cfg):
    import mysql.connector
    parametros = {clave: valor for clave, valor in cfg.items()
                  if clave != "database"}
    return mysql.connector.connect(connection_timeout=3, **parametros)


# Crea la base configurada y sus tablas, saltando las cabeceras del .sql
def preparar_base(cur, esquema, database):
    cur.execute("CREATE DATABASE IF NOT EXISTS `" + database + "`")
    cur.execute("USE `" + database + "`")
    for sentencia in esquema.split(";"):
        limpia = sentencia.strip()
        if not limpia or "DATABASE" in limpia.upper() or limpia.upper().startswith("USE"):
            continue
        cur.execute(limpia)


# Pasa un timestamp ISO de SQLite ("...T...Z") al formato DATETIME de MySQL
def fecha_mysql(valor):
    if isinstance(valor, str) and len(valor) >= 19 and valor[10] == "T":
        return valor[:10] + " " + valor[11:19]
    return valor


# Espeja una tabla de SQLite a MySQL en lotes de 1000 filas
def copiar_tabla(origen, destino, tabla):
    cur = origen.execute("SELECT * FROM " + tabla)
    columnas = [descripcion[0] for descripcion in cur.description]
    fechas = FECHAS_MYSQL.get(tabla, set())
    indices = {i for i, columna in enumerate(columnas) if columna in fechas}
    marcas = ",".join(["%s"] * len(columnas))
    sql = "INSERT INTO " + tabla + " VALUES (" + marcas + ")"
    total = 0
    for lote in iter(lambda: cur.fetchmany(LOTE), []):
        if indices:
            lote = [tuple(fecha_mysql(valor) if i in indices else valor
                          for i, valor in enumerate(fila)) for fila in lote]
        destino.executemany(sql, lote)
        total += len(lote)
    return total


# Vuelca todas las tablas desde el espejo SQLite a MySQL
def volcar(cfg, ruta_db, esquema):
    con = conectar(cfg)
    origen = sqlite3.connect(ruta_db)
    try:
        destino = con.cursor()
        preparar_base(destino, esquema, cfg["database"])
        destino.execute("SET FOREIGN_KEY_CHECKS=0")
        total = 0
        for tabla in TABLAS:
            destino.execute("DELETE FROM " + tabla)
            total += copiar_tabla(origen, destino, tabla)
        destino.execute("SET FOREIGN_KEY_CHECKS=1")
        con.commit()
        return total
    finally:
        origen.close()
        con.close()


# Imprime y devuelve el motivo por el que se sigue solo con SQLite
def aviso(mensaje):
    print("   MySQL: " + mensaje)
    return {"ok": False, "mensaje": mensaje}


# Punto de entrada: intenta el espejo MySQL y devuelve estado para el informe
def cargar_desde_sqlite(ruta_db, esquema):
    cfg = config_mysql()
    try:
        import mysql.connector  # noqa: F401  (dependencia opcional)
    except ImportError:
        return aviso("falta mysql-connector-python; sigo con SQLite")
    try:
        filas = volcar(cfg, ruta_db, esquema)
    except Exception as error:
        destino = cfg["host"] + ":" + str(cfg["port"])
        return aviso("fallo MySQL en " + destino + " (" + str(error) +
                     "); sigo con SQLite")
    destino = cfg["host"] + "/" + cfg["database"]
    print("   MySQL: " + str(filas) + " filas en " + destino)
    return {"ok": True, "mensaje": "cargado en " + destino}
