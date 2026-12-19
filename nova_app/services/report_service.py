"""Consultas de resultados y exportación CSV, XLSX y PDF sin servicios externos."""

from __future__ import annotations

import csv
from datetime import datetime
import html
import json
from pathlib import Path
import textwrap
import zipfile
import xml.etree.ElementTree as ET

from nova_app.database.connection import open_database


REPORTS = {
    "unidades": "Listado de unidades residenciales",
    "participantes": "Unidades participantes",
    "vehiculos": "Vehículos inscritos",
    "parqueaderos": "Inventario de parqueaderos",
    "compatibilidad": "Matriz de compatibilidad",
    "resultados": "Resultados por fase",
    "ganadores": "Listado de ganadores",
    "sin_asignacion": "Vehículos sin asignación",
    "parqueaderos_disponibles": "Parqueaderos disponibles después del sorteo",
    "torre": "Asignaciones por torre",
    "general": "Reporte general del sorteo",
}


def load_report(
    report_type: str, cycle_id: int | None = None, database_path: str | Path | None = None
) -> dict:
    if report_type not in REPORTS:
        raise ValueError("Seleccione un tipo de reporte válido.")
    with open_database(database_path) as connection:
        if report_type == "unidades":
            rows = connection.execute(
                "SELECT torre AS 'Torre', apartamento AS 'Apartamento', estado AS 'Estado', "
                "observaciones AS 'Observaciones' FROM unidades_residenciales ORDER BY torre, apartamento"
            ).fetchall()
        elif report_type == "parqueaderos":
            rows = connection.execute(
                "SELECT p.codigo AS 'Código', t.nombre AS 'Tipo', p.nivel AS 'Nivel', p.zona AS 'Zona', "
                "CASE WHEN p.es_accesible=1 THEN 'Sí' ELSE 'No' END AS 'Prioridad discapacidad', "
                "p.ubicacion AS 'Ubicación', p.estado AS 'Estado', p.ancho_m AS 'Ancho (m)', "
                "p.largo_m AS 'Largo (m)', p.altura_max_m AS 'Altura máxima (m)' "
                "FROM parqueaderos p JOIN tipos_parqueaderos t ON t.id=p.tipo_parqueadero_id ORDER BY p.codigo"
            ).fetchall()
        elif report_type == "compatibilidad":
            rows = connection.execute(
                "SELECT v.nombre AS 'Tipo de vehículo', p.nombre AS 'Tipo de parqueadero', "
                "CASE WHEN COALESCE(c.compatible,0)=1 THEN 'Sí' ELSE 'No' END AS 'Compatible' "
                "FROM tipos_vehiculos v CROSS JOIN tipos_parqueaderos p "
                "LEFT JOIN compatibilidades c ON c.tipo_vehiculo_id=v.id AND c.tipo_parqueadero_id=p.id "
                "ORDER BY v.orden, p.nombre"
            ).fetchall()
        elif report_type == "participantes":
            _require_cycle(cycle_id)
            rows = connection.execute(
                "SELECT u.torre AS 'Torre', u.apartamento AS 'Apartamento', "
                "CASE WHEN pc.participa=1 THEN 'Sí' ELSE 'No' END AS 'Participa', "
                "CASE WHEN pc.tipo_residente='ARRENDATARIO' THEN 'Arrendatario' ELSE 'Propietario' END AS 'Tipo de residente', "
                "CASE WHEN pc.prioridad_discapacidad=1 THEN 'Sí' ELSE 'No' END AS 'Prioridad discapacidad', "
                "u.estado AS 'Estado de unidad', COALESCE(pc.observaciones,'') AS 'Observaciones' "
                "FROM unidades_residenciales u LEFT JOIN participaciones_ciclo pc "
                "ON pc.unidad_id=u.id AND pc.ciclo_id=? WHERE COALESCE(pc.participa,0)=1 "
                "ORDER BY u.torre, u.apartamento", (cycle_id,)
            ).fetchall()
        elif report_type == "vehiculos":
            _require_cycle(cycle_id)
            rows = connection.execute(
                "SELECT u.torre AS 'Torre', u.apartamento AS 'Apartamento', v.placa AS 'Placa', "
                "t.nombre AS 'Tipo de vehículo', v.marca AS 'Marca', v.modelo AS 'Modelo', v.estado AS 'Estado' "
                "FROM vehiculos v JOIN unidades_residenciales u ON u.id=v.unidad_id "
                "JOIN tipos_vehiculos t ON t.id=v.tipo_vehiculo_id "
                "JOIN participaciones_ciclo pc ON pc.unidad_id=u.id "
                "WHERE pc.ciclo_id=? AND pc.participa=1 ORDER BY u.torre,u.apartamento,v.placa", (cycle_id,)
            ).fetchall()
        elif report_type == "parqueaderos_disponibles":
            _require_cycle(cycle_id)
            draw = connection.execute(
                "SELECT id, instantanea_entradas FROM sorteos "
                "WHERE ciclo_id=? AND estado<>'INVALIDADO' "
                "ORDER BY numero_simulacion DESC LIMIT 1", (cycle_id,)
            ).fetchone()
            if draw is None:
                rows = []
            else:
                snapshot = json.loads(draw["instantanea_entradas"])
                parking_ids = [int(item["id"]) for item in snapshot.get("parking", [])]
                rows = _available_parking_rows(connection, draw["id"], parking_ids)
        elif report_type in ("resultados", "ganadores", "sin_asignacion", "torre"):
            _require_cycle(cycle_id)
            draw = connection.execute(
                "SELECT id FROM sorteos WHERE ciclo_id=? ORDER BY numero_simulacion DESC LIMIT 1", (cycle_id,)
            ).fetchone()
            if draw is None:
                rows = []
            elif report_type == "torre":
                rows = connection.execute(
                    "SELECT u.torre AS 'Torre', COUNT(*) AS 'Asignaciones', "
                    "COUNT(DISTINCT u.id) AS 'Unidades beneficiadas' "
                    "FROM asignaciones a JOIN unidades_residenciales u ON u.id=a.unidad_id "
                    "WHERE a.ciclo_id=? GROUP BY u.torre ORDER BY u.torre", (cycle_id,)
                ).fetchall()
            else:
                clause = "AND r.estado='ASIGNADO'" if report_type == "ganadores" else (
                    "AND r.estado='SIN_ASIGNACION'" if report_type == "sin_asignacion" else ""
                )
                rows = connection.execute(
                    "SELECT f.orden AS 'Fase número', f.nombre AS 'Fase', u.torre AS 'Torre', "
                    "u.apartamento AS 'Apartamento', "
                    "CASE WHEN pc.tipo_residente='ARRENDATARIO' THEN 'Arrendatario' ELSE 'Propietario' END AS 'Tipo de residente', "
                    "v.placa AS 'Placa', t.nombre AS 'Vehículo', "
                    "COALESCE(p.codigo,'') AS 'Parqueadero', r.estado AS 'Resultado', "
                    "CASE WHEN r.es_prioritario=1 THEN 'Sí' ELSE 'No' END AS 'Prioridad', r.motivo AS 'Motivo' "
                    "FROM resultados_simulacion r JOIN fases_sorteo f ON f.id=r.fase_sorteo_id "
                    "JOIN unidades_residenciales u ON u.id=r.unidad_id JOIN vehiculos v ON v.id=r.vehiculo_id "
                    "JOIN participaciones_ciclo pc ON pc.ciclo_id=? AND pc.unidad_id=r.unidad_id "
                    "JOIN tipos_vehiculos t ON t.id=v.tipo_vehiculo_id LEFT JOIN parqueaderos p ON p.id=r.parqueadero_id "
                    f"WHERE r.sorteo_id=? {clause} ORDER BY f.orden,u.torre,u.apartamento,v.placa", (cycle_id, draw[0])
                ).fetchall()
        else:  # reporte general
            _require_cycle(cycle_id)
            rows = _general_report_rows(connection, cycle_id)

    data = [dict(row) for row in rows]
    columns = list(data[0].keys()) if data else _empty_columns(report_type)
    return {
        "title": REPORTS[report_type],
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "columns": columns,
        "rows": [[row.get(column) for column in columns] for row in data],
    }


def export_report(report: dict, destination: str | Path, file_type: str) -> Path:
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    file_type = file_type.lower()
    if file_type == "csv":
        with target.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(report["columns"])
            writer.writerows(report["rows"])
    elif file_type in ("xlsx", "excel"):
        _write_xlsx(report, target)
    elif file_type == "pdf":
        _write_pdf(report, target)
    else:
        raise ValueError("Formato de exportación no compatible.")
    return target


def _general_report_rows(connection, cycle_id: int) -> list[dict]:
    total_units = connection.execute("SELECT COUNT(*) FROM unidades_residenciales").fetchone()[0]
    participating = connection.execute(
        "SELECT COUNT(*) FROM participaciones_ciclo WHERE ciclo_id=? AND participa=1", (cycle_id,)
    ).fetchone()[0]
    vehicles = connection.execute(
        "SELECT COUNT(*) FROM vehiculos v JOIN participaciones_ciclo pc ON pc.unidad_id=v.unidad_id "
        "JOIN unidades_residenciales u ON u.id=v.unidad_id "
        "WHERE pc.ciclo_id=? AND pc.participa=1 AND v.estado='ACTIVO' AND u.estado='ACTIVA'", (cycle_id,)
    ).fetchone()[0]
    parking = connection.execute("SELECT COUNT(*) FROM parqueaderos").fetchone()[0]
    available = connection.execute("SELECT COUNT(*) FROM parqueaderos WHERE estado='DISPONIBLE'").fetchone()[0]
    assigned = connection.execute("SELECT COUNT(*) FROM asignaciones WHERE ciclo_id=?", (cycle_id,)).fetchone()[0]
    draw = connection.execute(
        "SELECT id FROM sorteos WHERE ciclo_id=? ORDER BY numero_simulacion DESC LIMIT 1", (cycle_id,)
    ).fetchone()
    unassigned = connection.execute(
        "SELECT COUNT(*) FROM resultados_simulacion WHERE sorteo_id=? AND estado='SIN_ASIGNACION'",
        (draw[0] if draw else -1,),
    ).fetchone()[0]
    priority = connection.execute(
        "SELECT COUNT(*) FROM asignaciones WHERE ciclo_id=? AND es_prioritaria=1", (cycle_id,)
    ).fetchone()[0]
    phase_rows = connection.execute(
        "SELECT f.orden, f.nombre, f.participantes_habilitados, f.ganadores "
        "FROM fases_sorteo f JOIN sorteos s ON s.id=f.sorteo_id "
        "WHERE s.ciclo_id=? ORDER BY s.numero_simulacion DESC,f.orden LIMIT 12", (cycle_id,)
    ).fetchall()
    rows = [
        {"Indicador": "Unidades registradas", "Valor": total_units},
        {"Indicador": "Unidades participantes", "Valor": participating},
        {"Indicador": "Vehículos activos inscritos", "Valor": vehicles},
        {"Indicador": "Parqueaderos inventariados", "Valor": parking},
        {"Indicador": "Parqueaderos disponibles", "Valor": available},
        {"Indicador": "Asignaciones ejecutadas", "Valor": assigned},
        {"Indicador": "Vehículos sin asignación", "Valor": unassigned},
        {"Indicador": "Asignaciones prioritarias ejecutadas", "Valor": priority},
    ]
    rows.extend(
        {"Indicador": f"Fase {row['orden']} · {row['nombre']} · participantes", "Valor": row["participantes_habilitados"]}
        for row in phase_rows
    )
    rows.extend(
        {"Indicador": f"Fase {row['orden']} · {row['nombre']} · ganadores", "Valor": row["ganadores"]}
        for row in phase_rows
    )
    return rows


def _available_parking_rows(connection, draw_id: int, parking_ids: list[int]) -> list:
    if not parking_ids:
        return []
    placeholders = ",".join("?" for _ in parking_ids)
    return connection.execute(
        "SELECT p.codigo AS 'Código', t.nombre AS 'Tipo de parqueadero', p.nivel AS 'Nivel', "
        "p.zona AS 'Zona', p.ubicacion AS 'Ubicación' "
        "FROM parqueaderos p JOIN tipos_parqueaderos t ON t.id=p.tipo_parqueadero_id "
        f"WHERE p.id IN ({placeholders}) AND NOT EXISTS ("
        "SELECT 1 FROM resultados_simulacion r "
        "WHERE r.sorteo_id=? AND r.parqueadero_id=p.id AND r.estado='ASIGNADO') "
        "ORDER BY p.codigo",
        (*parking_ids, draw_id),
    ).fetchall()


def _require_cycle(cycle_id: int | None) -> None:
    if cycle_id is None:
        raise ValueError("Seleccione un ciclo para este reporte.")


def _empty_columns(report_type: str) -> list[str]:
    columns = {
        "unidades": ["Torre", "Apartamento", "Estado", "Observaciones"],
        "participantes": ["Torre", "Apartamento", "Participa", "Tipo de residente", "Prioridad discapacidad", "Estado de unidad", "Observaciones"],
        "vehiculos": ["Torre", "Apartamento", "Placa", "Tipo de vehículo", "Marca", "Modelo", "Estado"],
        "parqueaderos": ["Código", "Tipo", "Nivel", "Zona", "Ubicación", "Estado", "Ancho (m)", "Largo (m)", "Altura máxima (m)"],
        "compatibilidad": ["Tipo de vehículo", "Tipo de parqueadero", "Compatible"],
        "resultados": ["Fase número", "Fase", "Torre", "Apartamento", "Tipo de residente", "Placa", "Vehículo", "Parqueadero", "Resultado", "Prioridad", "Motivo"],
        "ganadores": ["Fase número", "Fase", "Torre", "Apartamento", "Tipo de residente", "Placa", "Vehículo", "Parqueadero", "Resultado", "Prioridad", "Motivo"],
        "sin_asignacion": ["Fase número", "Fase", "Torre", "Apartamento", "Tipo de residente", "Placa", "Vehículo", "Parqueadero", "Resultado", "Prioridad", "Motivo"],
        "parqueaderos_disponibles": ["Código", "Tipo de parqueadero", "Nivel", "Zona", "Ubicación"],
        "torre": ["Torre", "Asignaciones", "Unidades beneficiadas"],
        "general": ["Indicador", "Valor"],
    }
    return columns[report_type]


def _write_xlsx(report: dict, destination: Path) -> None:
    rows = [report["columns"], *report["rows"]]
    sheet_rows = []
    for row_number, row in enumerate(rows, start=1):
        cells = []
        for column_number, value in enumerate(row, start=1):
            address = f"{_column_name(column_number)}{row_number}"
            if value is None:
                cells.append(f'<c r="{address}"/>')
            elif isinstance(value, bool):
                cells.append(f'<c r="{address}" t="b"><v>{int(value)}</v></c>')
            elif isinstance(value, (int, float)):
                cells.append(f'<c r="{address}"><v>{value}</v></c>')
            else:
                text_value = html.escape(_xml_safe_text(str(value)), quote=False)
                cells.append(f'<c r="{address}" t="inlineStr"><is><t xml:space="preserve">{text_value}</t></is></c>')
        sheet_rows.append(f'<row r="{row_number}">{"".join(cells)}</row>')
    worksheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>'
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Reporte" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        archive.writestr("xl/worksheets/sheet1.xml", worksheet)


def _write_pdf(report: dict, destination: Path) -> None:
    lines = [
        "NOVA-app · " + report["title"],
        "Generado: " + report["generated_at"],
        "",
        " | ".join(str(value) for value in report["columns"]),
        "-" * 100,
    ]
    for row in report["rows"]:
        text = " | ".join("" if value is None else str(value) for value in row)
        lines.extend(textwrap.wrap(text, width=112, replace_whitespace=True, drop_whitespace=True) or [""])
    page_chunks = [lines[index:index + 48] for index in range(0, max(1, len(lines)), 48)]
    objects: list[bytes] = []
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    page_object_ids = [4 + 2 * index for index in range(len(page_chunks))]
    kids = " ".join(f"{object_id} 0 R" for object_id in page_object_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_chunks)} >>".encode("ascii"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    for index, chunk in enumerate(page_chunks):
        page_id = 4 + 2 * index
        content_id = page_id + 1
        commands = ["BT", "/F1 9 Tf", "50 760 Td", "14 TL"]
        for line in chunk:
            raw = line.encode("cp1252", errors="replace").hex().upper()
            commands.append(f"<{raw}> Tj")
            commands.append("T*")
        commands.append("ET")
        stream = "\n".join(commands).encode("ascii")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>".encode("ascii")
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream")
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for object_number, obj in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{object_number} 0 obj\n".encode("ascii"))
        output.extend(obj)
        output.extend(b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    output.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("ascii")
    )
    destination.write_bytes(output)


def _column_name(number: int) -> str:
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _xml_safe_text(value: str) -> str:
    return "".join(
        character for character in value
        if character in "\t\n\r" or 0x20 <= ord(character) <= 0xD7FF
        or 0xE000 <= ord(character) <= 0xFFFD or 0x10000 <= ord(character) <= 0x10FFFF
    )
