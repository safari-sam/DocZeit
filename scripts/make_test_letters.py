"""Generate fictional German letters. No patient data is read from outside this script."""
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Frame, PageTemplate, BaseDocTemplate, FrameBreak

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'fixtures' / 'letters'
TEAL = colors.HexColor('#1F6F6B')


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont('Helvetica-Bold', 10)
    canvas.setFillColor(TEAL)
    canvas.drawCentredString(A4[0] / 2, 16 * mm, 'FIKTIVES TESTDOKUMENT')
    canvas.setFont('Helvetica', 8)
    canvas.drawRightString(A4[0] - 18 * mm, 16 * mm, f'Seite {doc.page}')
    canvas.restoreState()


def story(name='Erika Mustermann', dob='14.03.1958', dense=False):
    styles = getSampleStyleSheet()
    styles['BodyText'].fontName = 'Helvetica'
    styles['BodyText'].fontSize = 9 if dense else 10
    styles['BodyText'].leading = 13 if dense else 15
    styles.add(ParagraphStyle(name='Section', parent=styles['Heading2'], textColor=TEAL, spaceBefore=14, spaceAfter=8))
    body = styles['BodyText']
    p = lambda text: Paragraph(text, body)
    result = [Paragraph('Klinik am Beispielpark', styles['Title']), p('Fiktive Abteilung für Innere Medizin'), Spacer(1, 5 * mm),
              Paragraph('Entlassungsbrief', styles['Heading1']), p(f'Patient/in: {name}, geb. {dob}'),
              p('Beispielstraße 12, 80331 München'), p('Versichertennummer: A123456789'),
              p('Telefon: 089 12345678 | E-Mail: erika.beispiel@example.test'),
              p('Aufnahme: 02.11.2026 - Entlassung: 06.11.2026'),
              Paragraph('Diagnosen', styles['Section'])]
    for line in ['Arterielle Hypertonie', 'V.a. Diabetes mellitus Typ 2', 'Z.n. Appendektomie 1990']:
        result.append(p(line))
    if dense:
        result.extend([Paragraph('Verlauf', styles['Section']), p('Die Patientin stellte sich zur Verlaufskontrolle vor. Die weitere Behandlung erfolgt ambulant.'),
                       p('Familienanamnese: Vater mit Diabetes mellitus. Diese Angabe betrifft nicht die Patientin.'), FrameBreak()])
    result.append(Paragraph('Medikation bei Entlassung', styles['Section']))
    rows = [['Präparat', 'Stärke', 'Schema', 'Form / Weg', 'Status'],
            ['Ramipril', '5 mg', '1-0-0', 'Tablette / oral', ''],
            ['Metformin', '500 mg', '1-0-1', 'Tablette / oral', 'neu'],
            ['Atorvastatin', '20 mg', '0-0-1', '', ''],
            ['Pantoprazol', '40 mg', '1-0-0', '', 'abgesetzt'],
            ['Ibuprofen', '400 mg', 'bei Bedarf', '', '']]
    if dense:
        # A narrower table retains exact source phrases, using wrapped cells in two columns.
        rows = [['Medikation', 'Angaben']] + [[f'{r[0]} {r[1]}', ' | '.join(v for v in r[2:] if v)] for r in rows[1:]]
        widths = [42 * mm, 38 * mm]
    else:
        widths = [36 * mm, 24 * mm, 28 * mm, 46 * mm, 30 * mm]
    table = Table([[p(cell) for cell in row] for row in rows], colWidths=widths, repeatRows=1, hAlign='LEFT')
    table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E5F0EF')), ('GRID', (0, 0), (-1, -1), .4, colors.HexColor('#B8CFCD')), ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 6), ('TOPPADDING', (0, 0), (-1, -1), 7), ('BOTTOMPADDING', (0, 0), (-1, -1), 7)]))
    result.extend([table, Spacer(1, 6 * mm), p('Hinweis: Die Angaben sind ausschließlich für technische Tests bestimmt. Es wurden keine ICD-Codes angegeben.')])
    if dense:
        result.extend([Paragraph('Anmerkungen', styles['Section']), p('1) Dosisangaben unverändert aus dem fiktiven Medikationsplan übernommen. 2) Bei Bedarf ist keine regelmäßige Einnahmezeit angegeben.'), Spacer(1, 8 * mm)])
        stamp = Table([[Paragraph('FIKTIV<br/>TESTFREIGABE<br/>Keine klinische Verwendung', ParagraphStyle('Stamp', parent=body, alignment=TA_CENTER, textColor=TEAL))]], colWidths=[70 * mm])
        stamp.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), 2, TEAL), ('TOPPADDING', (0, 0), (-1, -1), 10), ('BOTTOMPADDING', (0, 0), (-1, -1), 10)]))
        result.append(stamp)
    return result


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for filename, name, dob in [('letter_clean.pdf', 'Erika Mustermann', '14.03.1958'), ('letter_wrong_patient.pdf', 'Max Mustermann', '02.07.1961')]:
        doc = SimpleDocTemplate(str(OUT / filename), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=20 * mm, bottomMargin=28 * mm, title='Fiktiver Entlassungsbrief')
        doc.build(story(name, dob), onFirstPage=footer, onLaterPages=footer)
    doc = BaseDocTemplate(str(OUT / 'letter_no_codes_dense.pdf'), pagesize=A4, title='Fiktiver dichter Entlassungsbrief')
    frames = [Frame(18 * mm, 28 * mm, 84 * mm, 249 * mm, id='left'), Frame(108 * mm, 28 * mm, 84 * mm, 249 * mm, id='right')]
    doc.addPageTemplates(PageTemplate(id='TwoColumns', frames=frames, onPage=footer))
    doc.build(story(dense=True))


if __name__ == '__main__':
    main()
