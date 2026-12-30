# ADR-0005: Mínimo privilegio con roles de grupo y usuarios de servicio

- **Estado:** aceptada (implementada en fase 1)
- **Fecha:** 2026-10-27

## Decisión
- Las **migraciones** crean roles de grupo sin login (`dp_pipeline`, `dp_transform`,
  `dp_reader`) y todos los permisos. No contienen secretos, así que se versionan.
- El **bootstrap** (`python -m datapulse.db.bootstrap`) crea usuarios de login con contraseñas
  tomadas de variables de entorno y los asigna a su grupo con `SET role` por defecto.
- Las contraseñas se escapan con `quote_literal()` de PostgreSQL (los comandos `CREATE/ALTER
  ROLE` no admiten parámetros enlazados en el servidor); nunca se interpolan crudas.
- En `prod` se exigen contraseñas de 16 o más caracteres; en cualquier entorno, no vacías.

## Matriz de permisos (verificada por `tests/integration/test_privileges.py`)
| Rol            | raw            | ops                     | staging | marts          |
|----------------|----------------|-------------------------|---------|----------------|
| `dp_pipeline`  | SELECT, INSERT | SELECT, INSERT, UPDATE  | —       | —              |
| `dp_transform` | SELECT         | —                       | owner   | owner          |
| `dp_reader`    | —              | SELECT                  | —       | SELECT         |

## Consecuencias
- Si la API se ve comprometida, no puede modificar datos ni leer `raw` (datos sin minimizar).
- Los roles son objetos de **clúster**: el downgrade de la migración no los borra (pueden estar
  en uso en otra base del mismo servidor, como la de pruebas). Es una limitación documentada.
- **Excepción acotada (2026-11-21):** la bandeja de cuarentena del panel necesita leer
  `raw.quarantine`. En lugar de dar `raw` a `dp_reader`, la migración 0003 crea la vista
  `ops.v_quarantine`. La vista corre con los permisos de su dueño y solo expone los errores,
  el lote, el archivo y los campos que una regla puede señalar (lista de la migración 0005),
  con el email enmascarado. Se retiran a `dp_pipeline` y `dp_transform` los permisos que
  heredarían en `ops`, para que la vista no sea una puerta a `raw`. Una prueba de integración lo verifica.
- La migración 0004 aplica el mismo trato a `ops.v_order_lineage` (linaje de pedidos): de
  `raw.orders` solo expone estado, fechas, lote, archivo y fila, sin líneas ni `_extra`.
