import csv
import os
from typing import List, Dict, Any
from openpyxl import Workbook
from openpyxl.styles import Alignment
from docx import Document
from html import escape
from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, PageBreak, Spacer, BaseDocTemplate, Frame, NextPageTemplate, PageTemplate
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.lib.enums import TA_RIGHT, TA_LEFT

from .models import Ticket
from .config import Config

class Exporter:
    def __init__(self, output_dir: str = "."):
        self.output_dir = output_dir

    def _get_path(self, filename: str) -> str:
        return os.path.join(self.output_dir, filename)

    def _prepare_data(self, tickets: List[Ticket]) -> List[Dict[str, str]]:
        data = []
        for t in tickets:
            if t.computer and t.justification:
                data.append({
                    "Ticket Number": t.ticket_number,
                    "Ticket ID": t.ticket_id,
                    "Ticket URL": t.ticket_url,
                    "Timestamp": t.timestamp,
                    "Sender": t.sender,
                    "Assigned To": t.assigned_to,
                    "Computer": t.computer,
                    "Business Justification": t.justification
                })
        return data

    def export_csv(self, tickets: List[Ticket], filename: str = "tickets.csv"):
        data = self._prepare_data(tickets)
        if not data: return
        path = self._get_path(filename)
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=data[0].keys())
            writer.writeheader()
            writer.writerows(data)
        print(f"Saved {path}")

    def export_xlsx(self, tickets: List[Ticket], filename: str = "tickets.xlsx"):
        data = self._prepare_data(tickets)
        if not data: return
        path = self._get_path(filename)
        wb = Workbook()
        ws = wb.active
        ws.title = "Computers"
        ws.append(list(data[0].keys()))
        for d in data:
            ws.append(list(d.values()))
        for col in ws.columns:
            for cell in col:
                cell.alignment = Alignment(wrap_text=True)
        wb.save(path)
        print(f"Saved {path}")

    def export_docx(self, tickets: List[Ticket], filename: str = "tickets.docx"):
        data = self._prepare_data(tickets)
        if not data: return
        path = self._get_path(filename)
        doc = Document()
        doc.add_heading("Computers and Business Justifications", 0)
        table = doc.add_table(rows=1, cols=len(data[0]))
        hdr_cells = table.rows[0].cells
        for i, k in enumerate(data[0].keys()):
            hdr_cells[i].text = k
        for d in data:
            row_cells = table.add_row().cells
            for i, v in enumerate(d.values()):
                row_cells[i].text = str(v)
        doc.save(path)
        print(f"Saved {path}")

    def export_html(self, tickets: List[Ticket], filename: str = "tickets.html"):
        data = self._prepare_data(tickets)
        if not data: return
        path = self._get_path(filename)
        html = """<!DOCTYPE html><html><head><meta charset="UTF-8"><title>Computers</title>
<style>table,th,td{border:1px solid black;border-collapse:collapse;padding:5px;}th{background:#ddd;}</style>
</head><body><h1>Computers and Business Justifications</h1><table><tr>"""
        for k in data[0].keys():
            html += f"<th>{escape(k)}</th>"
        html += "</tr>"
        for d in data:
            html += "<tr>" + "".join(f"<td>{escape(str(v)).replace(chr(10), '<br>')}</td>" for v in d.values()) + "</tr>"
        html += "</table></body></html>"
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"Saved {path}")

    def export_pdf(self, tickets: List[Ticket], config: Config, filename: str = "tickets.pdf"):
        data = self._prepare_data(tickets)
        if not data: return
        path = self._get_path(filename)
        
        # ... logic for PDF export ...
        # Since the PDF export logic is quite verbose and specific to reportlab with custom templates
        # I will reuse the logic from the original script but wrapped in this class.
        
        # Global context for PDF generation (recreating the hack from original script but cleaner if possible)
        # For simplicity, we'll keep the module-level function reference or inner function approach.
        
        self._generate_pdf_grouped(data, config, path)
        print(f"Saved {path}")

    def _generate_pdf_grouped(self, data, config: Config, filename):
        # Implementation adapted from original tktscp.py
        group_by = config.pdf.group_by
        custom_field = config.pdf.custom_field

        grouping_field_map = {
            "ticket_id": {"data_key": "Ticket ID", "display_name": "Ticket ID"},
            "sender": {"data_key": "Sender", "display_name": "Sender"},
            "timestamp": {"data_key": "Timestamp", "display_name": "Timestamp"},
            "assigned_to": {"data_key": "Assigned To", "display_name": "Assigned To"},
            "ticket_number": {"data_key": "Ticket Number", "display_name": "Ticket Number"}
        }

        key_for_grouping = None
        group_display_name = None

        if group_by == "custom" and custom_field:
            key_for_grouping = custom_field
            group_display_name = custom_field
        elif group_by in grouping_field_map:
            key_for_grouping = grouping_field_map[group_by]["data_key"]
            group_display_name = grouping_field_map[group_by]["display_name"]
        else:
            key_for_grouping = None
            group_display_name = "All Tickets"

        page_width, page_height = landscape(letter)
        margin_left = 0.7 * inch
        margin_right = 0.7 * inch
        margin_top = 1.1 * inch 
        margin_bottom = 0.5 * inch
        frame_width = page_width - margin_left - margin_right
        frame_height = page_height - margin_top - margin_bottom

        main_frame = Frame(margin_left, margin_bottom, frame_width, frame_height,
                            id='main_content_frame',
                            leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)

        # Context for onPage callback
        current_group_context = {}

        def on_page_template(canvas_obj, doc_obj):
            canvas_obj.saveState()
            styles_for_header = getSampleStyleSheet()
            styleH_main = ParagraphStyle(name='MainReportTitle', parent=styles_for_header["h1"], alignment=TA_LEFT, spaceAfter=0.1 * inch)
            styleH_group = ParagraphStyle(name='GroupHeaderStyle', parent=styles_for_header["h3"], alignment=TA_LEFT, spaceAfter=0.1 * inch)
            styleN_footer = ParagraphStyle(name='FooterPageNum', parent=styles_for_header["Normal"], fontSize=8, alignment=TA_RIGHT, textColor=colors.gray)

            report_title_text = "Computers and Business Justification Report"
            report_title_para = Paragraph(report_title_text, styleH_main)
            report_title_para.wrapOn(canvas_obj, doc_obj.width, doc_obj.topMargin - 0.2 * inch)
            report_title_para.drawOn(canvas_obj, doc_obj.leftMargin, doc_obj.height + doc_obj.topMargin - report_title_para.height - 0.1 * inch)

            group_header_y_start = doc_obj.height + doc_obj.topMargin - report_title_para.height - 0.3 * inch
            group_data = current_group_context.get(doc_obj.page, {})

            if group_data:
                group_key_val = group_data['group_key_val']
                group_display_name = group_data['group_display_name']
                page_in_group = group_data['page_in_group']
                total_pages_for_group = group_data['total_pages_for_group']
                title_suffix = ""
                if page_in_group > 1:
                    title_suffix = f" (cont'd - Page {page_in_group} of {total_pages_for_group})"
                header_text = f"<b>Grouped by {group_display_name}: {escape(str(group_key_val))}</b>{title_suffix}"
                group_header_para = Paragraph(header_text, styleH_group)
                group_header_para.wrapOn(canvas_obj, doc_obj.width, 0.5 * inch)
                group_header_para.drawOn(canvas_obj, doc_obj.leftMargin, group_header_y_start - group_header_para.height)

            global_page_num_text = f"Page {doc_obj.page}"
            global_page_num_para = Paragraph(global_page_num_text, styleN_footer)
            global_page_num_para.wrapOn(canvas_obj, doc_obj.width, 0.5 * inch)
            global_page_num_para.drawOn(canvas_obj, doc_obj.leftMargin + doc_obj.width - global_page_num_para.width, 0.3 * inch)
            canvas_obj.restoreState()

        doc_template = BaseDocTemplate(filename, pagesize=landscape(letter), leftMargin=margin_left, rightMargin=margin_right, topMargin=margin_top, bottomMargin=margin_bottom)
        doc_template.addPageTemplates([PageTemplate(id='GroupedPage', frames=main_frame, onPage=on_page_template)])

        styles = getSampleStyleSheet()
        styleN = styles["Normal"]
        styleN.wordWrap = 'CJK'
        link_style = ParagraphStyle(name='LinkStyle', parent=styles['Normal'], textColor=colors.blue, underline=1)

        headers = list(data[0].keys())
        grouped = {}
        if key_for_grouping:
            for row in data:
                group_val = row.get(key_for_grouping, "Unknown")
                grouped.setdefault(group_val, []).append(row)
        else:
            grouped["All"] = data

        group_page_info = {}
        temp_filename_prefix = f"temp_group_calc_{os.getpid()}_"
        temp_main_frame_for_calc = Frame(margin_left, margin_bottom, frame_width, frame_height, id='temp_frame_for_calc', leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)

        for group_key_val, rows in grouped.items():
            temp_filename_for_current_group = temp_filename_prefix + str(hash(group_key_val)) + ".pdf"
            temp_doc_template = BaseDocTemplate(temp_filename_for_current_group, pagesize=landscape(letter), leftMargin=margin_left, rightMargin=margin_right, topMargin=margin_top, bottomMargin=margin_bottom)
            temp_doc_template.addPageTemplates([PageTemplate(id='TempPage', frames=temp_main_frame_for_calc)])
            
            temp_flowables = [Spacer(1, 0.1 * inch)]
            temp_table_data = [[Paragraph(h, styles['h5']) for h in headers]]
            if not rows: temp_table_data.append([Paragraph("", styleN) for _ in headers])

            for row in rows:
                row_cells = []
                for h in headers:
                    cell_val = row.get(h, "")
                    cleaned_val = str(cell_val).strip().replace('\n', ' ')
                    if h == "Ticket Number" and "Ticket URL" in row:
                        link_text = escape(cleaned_val)
                        link_url = row["Ticket URL"]
                        row_cells.append(Paragraph(f'<link href="{link_url}">{link_text}</link>', link_style))
                    else:
                        row_cells.append(Paragraph(escape(cleaned_val), styleN))
                temp_table_data.append(row_cells)

            # Filter headers to exclude Ticket URL from the visual table
            display_headers = [h for h in headers if h != "Ticket URL"]
            
            col_proportions = {"Ticket Number": 0.10, "Ticket ID": 0.08, "Timestamp": 0.12, "Sender": 0.15, "Assigned To": 0.12, "Computer": 0.13, "Business Justification": 0.30}
            effective_proportions_sum = sum(col_proportions.get(h, 0.1) for h in display_headers)
            
            temp_col_widths = []
            for h in display_headers:
                 width = (col_proportions.get(h, 0.1) / effective_proportions_sum) * frame_width
                 temp_col_widths.append(width)

            temp_table_data = [[Paragraph(h, styles['h5']) for h in display_headers]]
            if not rows: temp_table_data.append([Paragraph("", styleN) for _ in display_headers])

            for row in rows:
                row_cells = []
                for h in display_headers:
                    cell_val = row.get(h, "")
                    cleaned_val = str(cell_val).strip().replace('\n', ' ')
                    # Truncate very long fields to prevent huge cells breaking layout
                    if len(cleaned_val) > 1000:
                        cleaned_val = cleaned_val[:1000] + "..."
                    
                    if h == "Ticket Number" and "Ticket URL" in row:
                        link_text = escape(cleaned_val)
                        link_url = row["Ticket URL"]
                        row_cells.append(Paragraph(f'<link href="{link_url}">{link_text}</link>', link_style))
                    else:
                        row_cells.append(Paragraph(escape(cleaned_val), styleN))
                temp_table_data.append(row_cells)

            temp_table = Table(temp_table_data, colWidths=temp_col_widths, repeatRows=1)
            temp_table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4CAF50')), ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'), ('FONTSIZE', (0, 0), (-1, -1), 8), ('ALIGN', (0, 0), (-1, -1), 'LEFT'), ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('BOTTOMPADDING', (0, 0), (-1, 0), 6), ('TOPPADDING', (0, 0), (-1, 0), 6), ('LEFTPADDING', (0, 0), (-1, -1), 4), ('RIGHTPADDING', (0, 0), (-1, -1), 4), ('GRID', (0, 0), (-1, -1), 0.25, colors.black), ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F5F5F5')])]))
            temp_flowables.append(temp_table)

            try:
                temp_doc_template.multiBuild(temp_flowables)
                calculated_pages = getattr(temp_doc_template, '_pageCount', 0)
                group_page_info[group_key_val] = max(1, calculated_pages)
            except Exception as e:
                print(f"Error building temp doc: {e}")
                group_page_info[group_key_val] = 1
            finally:
                if os.path.exists(temp_filename_for_current_group):
                    try: os.remove(temp_filename_for_current_group)
                    except: pass

        current_global_page_counter = 1
        all_flowables_for_document = []

        for group_key_val, rows in grouped.items():
            total_pages_for_current_group = group_page_info.get(group_key_val, 1)
            for i in range(1, total_pages_for_current_group + 1):
                global_page_num_for_this_slot = current_global_page_counter + i - 1
                current_group_context[global_page_num_for_this_slot] = {'group_key_val': group_key_val, 'group_display_name': group_display_name, 'page_in_group': i, 'total_pages_for_group': total_pages_for_current_group}
            
            group_content_flowables = [Spacer(1, 0.1 * inch)]
            # Filter headers to exclude Ticket URL from the visual table
            display_headers = [h for h in headers if h != "Ticket URL"]

            group_table_data = [[Paragraph(h, styles['h5']) for h in display_headers]]
            if not rows: group_table_data.append([Paragraph("", styleN) for _ in display_headers])
            
            for row in rows:
                row_cells = []
                for h in display_headers:
                    cell_val = row.get(h, "")
                    cleaned_val = str(cell_val).strip().replace('\n', ' ')
                    # Truncate very long fields to prevent huge cells breaking layout
                    if len(cleaned_val) > 1000:
                        cleaned_val = cleaned_val[:1000] + "..."
                    
                    if h == "Ticket Number" and "Ticket URL" in row:
                        link_text = escape(cleaned_val)
                        link_url = row["Ticket URL"]
                        row_cells.append(Paragraph(f'<link href="{link_url}">{link_text}</link>', link_style))
                    else:
                        row_cells.append(Paragraph(escape(cleaned_val), styleN))
                group_table_data.append(row_cells)

            current_group_table = Table(group_table_data, colWidths=temp_col_widths, repeatRows=1)
            current_group_table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4CAF50')), ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'), ('FONTSIZE', (0, 0), (-1, -1), 8), ('ALIGN', (0, 0), (-1, -1), 'LEFT'), ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('BOTTOMPADDING', (0, 0), (-1, 0), 6), ('TOPPADDING', (0, 0), (-1, 0), 6), ('LEFTPADDING', (0, 0), (-1, -1), 4), ('RIGHTPADDING', (0, 0), (-1, -1), 4), ('GRID', (0, 0), (-1, -1), 0.25, colors.black), ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F5F5F5')])]))
            all_flowables_for_document.append(current_group_table)
            
            current_global_page_counter += total_pages_for_current_group
            if group_key_val != list(grouped.keys())[-1]:
                all_flowables_for_document.append(PageBreak())

        doc_template.build(all_flowables_for_document)
