"""Server-side exports, using the same ledger and summary as the HTML report."""
from io import BytesIO
from xml.sax.saxutils import escape


def metadata(context):
    p = context['period']
    return [
        ('Company', "King's Confectionery"), ('Report', 'Monthly Accounts Summary'),
        ('Reporting period', str(p)), ('Statement preparation date', str(p.statement_date)),
        ('Status', p.status), ('Service charge percentage', str(p.service_charge_percentage)),
        ('Service charge override', str(p.service_charge_override) if p.service_charge_override is not None else 'None'),
        ('Override reason', p.override_reason), ('Total shares', str(p.total_number_of_shares)),
        ('Proposed distribution date', str(p.proposed_distribution_date or 'Not set')),
        ('Actual profit payment date', str(p.profit.disburseDate if p.profit and p.profit.disburseDate else 'Not paid in this period')),
        ('Loan policy', p.get_loan_policy_display()), ('Loan policy reason', p.policy_reason),
        ('Opening balance adjustment reason', p.opening_adjustment_reason), ('Remarks', p.remarks),
    ]


def ledger_data(context):
    p = context['period']
    rows = [['SL', 'Date', 'Particulars', 'Cash In (BDT)', 'Cash Out (BDT)', 'Running Balance (BDT)'],
            ['', 'Opening', 'Opening balance', '', '', p.opening_balance]]
    for index, row in enumerate(context['rows'], 1):
        e = row['entry']
        rows.append([index, str(e.transaction_date), e.particulars,
                     e.amount if e.transaction_type == 'in' else '',
                     e.amount if e.transaction_type == 'out' else '', row['balance']])
    s = context['summary']
    rows.append(['', '', 'Totals', s['total_cash_in'], s['total_cash_out'], s['actual_closing_balance']])
    return rows


def reserve_data(context):
    return [['Category', 'Description', 'Applicable period', 'Reserved', 'Utilized', 'Outstanding', 'Status']] + [
        [r.category, r.description, f'{r.applicable_year}-{r.applicable_month:02d}',
         r.reserved_amount, r.utilized_amount, r.outstanding_balance, r.status] for r in context['reserves']]


def excel_report(context):
    from decimal import Decimal
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, rows in [('Statement', metadata(context) + [[]] + ledger_data(context)),
                        ('Reserves', reserve_data(context)),
                        ('Profit summary', [('Metric', 'BDT')] + context['summary_rows'])]:
        sheet = workbook.create_sheet(title)
        for row in rows:
            sheet.append(row)
            for cell, value in zip(sheet[sheet.max_row], row):
                # Never interpret user descriptions or references as Excel formulas.
                if isinstance(value, str):
                    cell.data_type = 's'
                elif isinstance(value, Decimal):
                    cell.number_format = '#,##0.00;[Red]-#,##0.00'
                cell.alignment = Alignment(vertical='top', wrap_text=True)
        for cell in sheet[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='245AB5')
        for col in range(1, sheet.max_column + 1):
            sheet.column_dimensions[get_column_letter(col)].width = 38 if col in (1, 2, 3) else 23
        sheet.freeze_panes = 'A2'
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.orientation = 'landscape'
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
    sheet = workbook['Statement']
    header = len(metadata(context)) + 2
    sheet.freeze_panes = f'D{header + 1}'
    sheet.auto_filter.ref = f'A{header}:F{sheet.max_row-1}'
    sheet.print_title_rows = f'1:{header}'
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def pdf_report(context):
    from decimal import Decimal
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    stream = BytesIO()
    document = SimpleDocTemplate(stream, pagesize=landscape(A4), rightMargin=28, leftMargin=28,
                                 topMargin=28, bottomMargin=28, title="King's Monthly Accounts " + str(context['period']))
    styles = getSampleStyleSheet()
    styles['BodyText'].fontSize = 8
    styles['BodyText'].leading = 11
    story = [Paragraph("King's Confectionery - Monthly Accounts Summary", styles['Title'])]
    for label, value in metadata(context)[2:]:
        story.append(Paragraph(escape(f'{label}: {value}'), styles['BodyText']))
    story.append(Spacer(1, 12))

    def table(rows, widths):
        formatted = [[Paragraph(escape(f'{v:,.2f}' if isinstance(v, Decimal) else str(v)), styles['BodyText']) for v in row] for row in rows]
        result = Table(formatted, colWidths=widths, repeatRows=1, hAlign='LEFT')
        result.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e9eff8')),
            ('GRID', (0, 0), (-1, -1), .3, colors.HexColor('#cbd5e1')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
        return result

    story.append(table(ledger_data(context), [30, 70, 330, 110, 110, 110]))
    story.extend([Spacer(1, 14), Paragraph('Reserve Fund Summary', styles['Heading2']),
                  table(reserve_data(context), [85, 225, 80, 90, 90, 90, 100])])
    story.extend([Spacer(1, 14), Paragraph('Profit Distribution Summary (BDT)', styles['Heading2']),
                  table([['Metric', 'Amount']] + context['summary_rows'], [480, 280])])
    story.append(Paragraph('Cash-basis settlement surplus is not accrual accounting profit. Unpaid obligations do not reduce actual cash. The rounding residual is allocated to the final share.', styles['BodyText']))
    def page_number(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 8)
        canvas.drawRightString(810, 16, f'Page {doc.page}')
        canvas.restoreState()
    document.build(story, onFirstPage=page_number, onLaterPages=page_number)
    return stream.getvalue()
