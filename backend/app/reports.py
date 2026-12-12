from io import BytesIO
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Font, PatternFill
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .analytics import CURRENCY_METRICS
from .currency import DEFAULT_CURRENCY, format_amount

def rows_for(company, dataset, report, result, quality):
    return {
        "Report": [["Company", company.name], ["Industry", company.industry], ["Dataset", dataset.name],
                   ["Generated", report.created_at.isoformat()], ["Period start", report.filters.get("start") or "Earliest available"],
                   ["Period end", report.filters.get("end") or "Latest available"], ["Currency", result["currency"] or "As reported"],
                   ["Rows matching filters", result["rows"]]],
        "Business KPIs": [["Measure", "Value", "Notes"]] + [[entry["label"], entry["value"], entry["reason"]]
                          for entry in result["metrics"].values()],
        **({"Dataset measures": [["Column", "Values", "Missing", "Minimum", "Average", "Maximum"]] + [
            [column[key] for key in ("name", "count", "missing", "minimum", "average", "maximum")]
            for column in result["numeric_columns"]
        ]} if result.get("numeric_columns") else {}),
        "Data quality": [["Measure", "Value"]] + [[key.title(), quality.get(key)] for key in ("rows", "processed", "valid", "duplicates", "missing", "invalid", "score")]
                        + [[entry["type"], entry.get("count"), entry.get("column")] for entry in quality.get("issues", [])],
        "Monthly trends": [["Month", "Revenue", "Expenses", "Profit", "Units"]] + [
            [entry["period"], *(entry.get(key) for key in ("revenue", "expense", "profit", "units"))] for entry in result["trends"]],
        "Forecasts": [["Measure", "Month", "Estimate", "Lower", "Upper", "MAE", "RMSE"]] + [
            [key, point["period"], point["value"], point["lower"], point["upper"], entry.get("mae"), entry.get("rmse")]
            for key, entry in result["forecasts"].items() for point in entry.get("points", [])],
        "Anomalies": [["Measure", "Month", "Observed", "Baseline"]] + [
            [entry[key] for key in ("metric", "period", "value", "baseline")] for entry in result["anomalies"]],
        "Recommendations": [["Recommendation", "Finding", "Evidence", "Explanation", "Action", "Benefit", "Confidence", "Limitations"]] + [
            [entry[key] for key in ("title", "problem", "evidence", "explanation", "action", "benefit", "confidence", "limitations")]
            for entry in result["recommendations"]],
        "Limitations": [[item] for item in result["limitations"]],
    }


def monetary_cells(section, result):
    if section == "Business KPIs":
        return {row: (1,) for row, key in enumerate(result["metrics"], 1) if key in CURRENCY_METRICS}
    if section == "Monthly trends":
        return {row: (1, 2, 3) for row in range(1, len(result["trends"]) + 1)}
    if section == "Forecasts":
        keys = (key for key, entry in result["forecasts"].items() for _ in entry.get("points", []))
        return {row: (2, 3, 4, 5, 6) for row, key in enumerate(keys, 1) if key in CURRENCY_METRICS}
    if section == "Anomalies":
        return {row: (2, 3) for row, entry in enumerate(result["anomalies"], 1) if entry["metric"] in CURRENCY_METRICS}
    return {}


def pdf_trend(points, currency):
    points = points[-12:]
    styles = {
        "revenue": ("Revenue", "#218268"),
        "expense": ("Expenses", "#687cb4"),
        "profit": ("Profit", "#ac752a"),
    }
    series = [(label, color, [(index + 1, row[key]) for index, row in enumerate(points) if row.get(key) is not None])
              for key, (label, color) in styles.items()]
    series = [item for item in series if len(item[2]) >= 2]
    if not series:
        return None
    drawing = Drawing(460, 148)
    chart = LinePlot()
    chart.x, chart.y, chart.width, chart.height = 64, 31, 380, 95
    chart.data = [values for _, _, values in series]
    chart.xValueAxis.valueSteps = list(range(1, len(points) + 1))
    chart.xValueAxis.valueMin = 1
    chart.xValueAxis.valueMax = len(points)
    chart.xValueAxis.labelTextFormat = lambda tick: points[int(tick) - 1]["period"][2:]
    chart.xValueAxis.labels.fontSize = 7
    chart.yValueAxis.labels.fontSize = 7
    chart.yValueAxis.forceZero = 1
    for index, (label, color, _) in enumerate(series):
        chart.lines[index].strokeColor = colors.HexColor(color)
        chart.lines[index].strokeWidth = 2
        legend = f"{label} ({currency})" if currency else label
        drawing.add(String(70 + index * 100, 9, legend, fillColor=colors.HexColor(color), fontSize=8))
    drawing.add(chart)
    return drawing


def generate(company, dataset, report, result, quality):
    sections = rows_for(company, dataset, report, result, quality)
    currency = result["currency"]
    target = BytesIO()
    if report.format == "xlsx":
        book = Workbook()
        book.remove(book.active)
        for name, rows in sections.items():
            sheet = book.create_sheet(name)
            money = monetary_cells(name, result)
            for index, row in enumerate(rows):
                sheet.append(row)
                for cell in sheet[sheet.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
                    elif currency and isinstance(cell.value, (int, float)) and cell.column - 1 in money.get(index, ()):
                        prefix = "₹" if currency == DEFAULT_CURRENCY else f"{currency} "
                        cell.number_format = f'"{prefix}"#,##0.00'
            sheet.freeze_panes = "A2"
            for cell in sheet[1]:
                cell.font = Font(color="FFFFFF", bold=True)
                cell.fill = PatternFill("solid", fgColor="153859")
            for column in sheet.columns:
                sheet.column_dimensions[column[0].column_letter].width = min(65, max(15, max(len(str(cell.value or "")) for cell in column) + 2))
            if name == "Monthly trends" and len(rows) > 2:
                chart = LineChart()
                chart.title = "Monthly financial performance"
                if currency:
                    chart.y_axis.title = currency
                chart.add_data(Reference(sheet, min_col=2, max_col=4, min_row=1, max_row=len(rows)), titles_from_data=True)
                chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=len(rows)))
                sheet.add_chart(chart, "G2")
        book.save(target)
    else:
        styles = getSampleStyleSheet()
        styles["BodyText"].fontSize = 8
        story = [Paragraph("BizMind AI • Business performance report", styles["Title"])]
        for name, rows in sections.items():
            story.append(Paragraph(escape(name), styles["Heading2"]))
            if name == "Monthly trends" and (drawing := pdf_trend(result["trends"], currency)):
                story.append(drawing)
            if name == "Recommendations" and len(rows) > 1:
                for row in rows[1:]:
                    story.append(Paragraph(escape(row[0]), styles["Heading3"]))
                    for label, value in zip(rows[0][1:], row[1:]):
                        text = escape(str(value).replace("₹", "INR "))
                        story.append(Paragraph(f"<b>{escape(label)}</b> {text}", styles["BodyText"]))
                continue
            width = max(map(len, rows))
            money = monetary_cells(name, result)
            content = []
            for index, row in enumerate(rows):
                padded = row + [""] * (width - len(row))
                display = [format_amount(value, currency, rupee_symbol=False)
                           if currency and isinstance(value, (int, float)) and column in money.get(index, ())
                           else str(value if value is not None else "—")
                           for column, value in enumerate(padded)]
                content.append([Paragraph(escape(value)[:4000], styles["BodyText"]) for value in display])
            table = Table(content, colWidths=[460 / width] * width, repeatRows=1 if len(rows) > 1 else 0)
            table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                       ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.HexColor("#F1F6FC"), colors.white]),
                                       ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
            story.extend([table, Spacer(1, 10)])
        SimpleDocTemplate(target, title="BizMind AI performance report").build(story)
    return target.getvalue()
