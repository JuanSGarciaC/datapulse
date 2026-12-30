"""Gráficos Altair del dashboard (funciones puras: datos → especificación).

Reglas aplicadas (guía de visualización del proyecto):

* Un solo eje Y por gráfico; medidas de distinta escala van en gráficos distintos.
* Una serie → un solo color (azul), sin leyenda; ≥ 2 series → leyenda siempre.
* Colores categóricos en orden fijo (azul, naranja…), nunca generados.
* Colores de estado reservados (error/aviso) y siempre con etiqueta textual.
* Marcas finas: líneas de 2 px, barras con extremo redondeado de 4 px, tooltips.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any, Final

import altair as alt

# Paleta para fondo oscuro (contraste >= 4.5:1 sobre #111726): azul, naranja, aqua.
SERIES: Final = ("#5b9dff", "#ff8a5c", "#2fd4a0")
STATUS: Final = {"error": "#ff5d5d", "warn": "#ffc247", "ok": "#3ddc84"}
STATUS_LABEL: Final = {"error": "Error (cuarentena)", "warn": "Aviso"}
TEXT_MUTED: Final = "#9aa4b8"
GRID: Final = "#1f2738"


Figure = alt.Chart | alt.LayerChart


def _base(values: list[dict[str, Any]]) -> alt.Chart:
    data = alt.Data(values=values)
    return alt.Chart(data).properties(width="container", height=280)


def _configure[C: (alt.Chart, alt.LayerChart)](chart: C) -> C:
    configured: C = (
        chart.configure(background="transparent")
        .configure_axis(
            labelColor=TEXT_MUTED,
            titleColor=TEXT_MUTED,
            gridColor=GRID,
            domain=False,
            tickColor=GRID,
            labelFontSize=12,
            titleFontSize=12,
            titleFontWeight="normal",
        )
        .configure_view(strokeWidth=0)
        .configure_legend(orient="top", labelColor=TEXT_MUTED, title=None, labelFontSize=12)
    )
    return configured


def _num(value: Any) -> float:
    return float(Decimal(str(value))) if value is not None else 0.0


def revenue_by_day(daily: list[dict[str, Any]]) -> Figure:
    totals: dict[str, float] = defaultdict(float)
    for row in daily:
        totals[row["order_date"]] += _num(row["revenue"])
    values = [{"day": d, "revenue": round(v, 2)} for d, v in sorted(totals.items())]
    hover = alt.selection_point(fields=["day"], nearest=True, on="pointerover", empty=False)
    base = _base(values).encode(
        # Una marca por día: sin esto Vega pone marcas cada pocas horas y repite la fecha.
        # Escala UTC: «2026-01-01» es medianoche UTC y, en hora local, un navegador al oeste
        # de Greenwich lo mostraría como el día anterior.
        x=alt.X(
            "day:T",
            title=None,
            scale=alt.Scale(type="utc"),
            axis=alt.Axis(format="%d %b", labelAngle=0, tickCount={"interval": "day", "step": 1}),
        ),
        y=alt.Y("revenue:Q", title="Ingresos (USD)", axis=alt.Axis(format="~s")),
    )
    line = base.mark_line(strokeWidth=2, color=SERIES[0])
    area = base.mark_area(
        line=False,
        color=alt.Gradient(
            gradient="linear",
            stops=[
                alt.GradientStop(color="rgba(91,157,255,0)", offset=0),
                alt.GradientStop(color="rgba(91,157,255,0.35)", offset=1),
            ],
            x1=1, x2=1, y1=1, y2=0,
        ),
    )  # fmt: skip
    points = (
        base.mark_point(filled=True, size=80, color=SERIES[0])
        .encode(
            opacity=alt.condition(hover, alt.value(1), alt.value(0)),
            tooltip=[
                alt.Tooltip("utcyearmonthdate(day):T", title="Día", format="%Y-%m-%d"),
                alt.Tooltip("revenue:Q", title="Ingresos", format=",.2f"),
            ],
        )
        .add_params(hover)
    )
    return _configure(alt.LayerChart(layer=[area, line, points]))


def revenue_by_category(rows: list[dict[str, Any]]) -> Figure:
    values = [
        {"category": r["category"], "revenue": _num(r["revenue"]), "orders": r["orders"]}
        for r in rows
    ]
    chart = (
        _base(values)
        .mark_bar(color=SERIES[0], cornerRadiusEnd=4, height={"band": 0.7})
        .encode(
            y=alt.Y("category:N", sort="-x", title=None),
            x=alt.X("revenue:Q", title="Ingresos (USD)", axis=alt.Axis(format="~s")),
            tooltip=[
                alt.Tooltip("category:N", title="Categoría"),
                alt.Tooltip("revenue:Q", title="Ingresos", format=",.2f"),
                alt.Tooltip("orders:Q", title="Pedidos"),
            ],
        )
    )
    return _configure(chart.properties(height=max(160, 26 * len(values))))


def quality_failures(summary: list[dict[str, Any]], *, top: int = 15) -> Figure:
    failing = sorted((s for s in summary if s["rows_failed"] > 0), key=lambda s: -s["rows_failed"])[
        :top
    ]
    values = [
        {
            "rule": f"{s['table_name']} · {s['rule_name']}"[:70],
            "rule_full": f"{s['table_name']} · {s['rule_name']}",
            "rows_failed": s["rows_failed"],
            "severity": STATUS_LABEL.get(s["severity"], s["severity"]),
            "layer": "antes de cargar" if s["layer"] == "pre_load" else "tras transformar",
        }
        for s in failing
    ]
    domain = [STATUS_LABEL["error"], STATUS_LABEL["warn"]]
    chart = (
        _base(values)
        .mark_bar(cornerRadiusEnd=4, height={"band": 0.7})
        .encode(
            y=alt.Y("rule:N", sort="-x", title=None, axis=alt.Axis(labelLimit=320)),
            x=alt.X("rows_failed:Q", title="Filas que no cumplen la regla"),
            color=alt.Color(
                "severity:N",
                scale=alt.Scale(domain=domain, range=[STATUS["error"], STATUS["warn"]]),
                legend=alt.Legend(title=None),
            ),
            tooltip=[
                alt.Tooltip("rule_full:N", title="Regla"),
                alt.Tooltip("severity:N", title="Severidad"),
                alt.Tooltip("layer:N", title="Capa"),
                alt.Tooltip("rows_failed:Q", title="Filas"),
            ],
        )
    )
    return _configure(chart.properties(height=max(160, 26 * len(values))))


def rows_per_day(volumes: list[dict[str, Any]]) -> Figure:
    totals: dict[str, dict[str, int]] = defaultdict(lambda: {"Cargadas": 0, "Rechazadas": 0})
    for v in volumes:
        totals[v["day"]]["Cargadas"] += v["rows_loaded"] or 0
        totals[v["day"]]["Rechazadas"] += v["rows_rejected"] or 0
    values = [
        {"day": d, "kind": k, "rows": n}
        for d, kinds in sorted(totals.items())
        for k, n in kinds.items()
    ]
    chart = (
        _base(values)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            x=alt.X("day:O", title=None, axis=alt.Axis(labelAngle=0)),
            xOffset="kind:N",
            y=alt.Y("rows:Q", title="Filas"),
            color=alt.Color(
                "kind:N", scale=alt.Scale(domain=["Cargadas", "Rechazadas"], range=list(SERIES[:2]))
            ),
            tooltip=[
                alt.Tooltip("day:O", title="Día"),
                alt.Tooltip("kind:N", title="Tipo"),
                alt.Tooltip("rows:Q", title="Filas", format=","),
            ],
        )
    )
    return _configure(chart)


def duration_by_flow(volumes: list[dict[str, Any]]) -> Figure:
    per_flow: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for v in volumes:
        if v["avg_duration_s"] is not None:
            per_flow[v["flow_name"]].append(v)
    values = [
        {
            "flow": f,
            # Ponderada: un día con 24 ejecuciones pesa más que uno con una sola.
            "seconds": round(
                sum(d["avg_duration_s"] * d["runs"] for d in days) / sum(d["runs"] for d in days), 2
            ),
            "max": round(max(d["max_duration_s"] for d in days), 2),
        }
        for f, days in sorted(per_flow.items())
    ]
    chart = (
        _base(values)
        .mark_bar(color=SERIES[0], cornerRadiusEnd=4, height={"band": 0.7})
        .encode(
            y=alt.Y("flow:N", sort="-x", title=None),
            x=alt.X("seconds:Q", title="Duración media (s)"),
            tooltip=[
                alt.Tooltip("flow:N", title="Flujo"),
                alt.Tooltip("seconds:Q", title="Media (s)"),
                alt.Tooltip("max:Q", title="Máxima (s)"),
            ],
        )
    )
    return _configure(chart.properties(height=max(120, 34 * len(values))))


# Presupuesto de errores por lote de los contratos (TabularContract.max_error_rate y
# validate_orders): por encima, el lote entero se rechaza.
ERROR_BUDGET: Final = 0.2
SOURCES: Final = ("customers_csv", "orders_json", "products_api")


def quarantine_rate_by_run(runs: list[dict[str, Any]]) -> Figure:
    """Porcentaje de filas apartadas en cada ejecución de ingesta, con el presupuesto."""
    values = [
        {
            # Con segundos: las ingestas de un mismo flujo empiezan en el mismo minuto.
            "when": r["started_at"][5:19].replace("T", " "),
            "source": r["source_name"],
            "rate": (r["rows_rejected"] or 0) / r["rows_read"],
            "read": r["rows_read"],
            "rejected": r["rows_rejected"] or 0,
            "status": r["status"],
        }
        for r in sorted(runs, key=lambda r: r["started_at"])
        if r["source_name"] in SOURCES and r["rows_read"]
    ]
    lines = (
        _base(values)
        .mark_line(point=True, strokeWidth=2)
        .encode(
            x=alt.X(
                "when:O",
                title=None,
                sort=None,
                axis=alt.Axis(labelAngle=0, labelOverlap="greedy"),
            ),
            y=alt.Y("rate:Q", title="Filas en cuarentena", axis=alt.Axis(format="%")),
            color=alt.Color("source:N", scale=alt.Scale(domain=list(SOURCES), range=list(SERIES))),
            tooltip=[
                alt.Tooltip("when:O", title="Inicio (UTC)"),
                alt.Tooltip("source:N", title="Fuente"),
                alt.Tooltip("rate:Q", title="En cuarentena", format=".1%"),
                alt.Tooltip("rejected:Q", title="Filas apartadas", format=","),
                alt.Tooltip("read:Q", title="Filas leídas", format=","),
                alt.Tooltip("status:N", title="Estado"),
            ],
        )
    )
    budget = alt.Chart(alt.Data(values=[{"budget": ERROR_BUDGET}]))
    rule = budget.mark_rule(color=STATUS["error"], strokeDash=[6, 4], strokeWidth=2).encode(
        y="budget:Q"
    )
    label = budget.mark_text(
        color=STATUS["error"], align="right", dy=-8, fontSize=12, text="presupuesto por lote: 20 %"
    ).encode(y="budget:Q", x=alt.value("width"))
    return _configure(lines + rule + label)
