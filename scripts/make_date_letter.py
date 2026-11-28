"""Generate the fictional date/summary acceptance fixture. No real patient data."""
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor

ROOT=Path(__file__).resolve().parents[1]


def main():
    target=ROOT/'fixtures/letters/letter_dates.pdf';target.parent.mkdir(parents=True,exist_ok=True)
    c=canvas.Canvas(str(target),pagesize=A4);c.setTitle('Fictional date extraction fixture')
    width,height=A4
    c.setFillColor(HexColor('#1F6F6B'));c.rect(0,height-112,width,112,fill=1,stroke=0)
    c.setFillColorRGB(1,1,1);c.setFont('Helvetica-Bold',20);c.drawString(45,height-49,'Demo-Klinik Musterstadt')
    c.setFont('Helvetica',10);c.drawString(45,height-73,'FICTIONAL TEST DOCUMENT - NOT FOR CLINICAL USE')
    c.setFillColor(HexColor('#233632'));y=height-150
    def text(value,bold=False,size=11,gap=23):
        nonlocal y
        c.setFont('Helvetica-Bold' if bold else 'Helvetica',size);c.drawString(45,y,value);y-=gap
    text('Entlassungsbericht vom 14.11.2025',True,15,32)
    text('Patientin: Erika Mustermann, geb. 14.03.1958')
    text('Stationärer Aufenthalt vom 02.11. bis 14.11.2025')
    y-=16;text('Diagnosen:',True,12,26)
    text('Z.n. Appendektomie 1990')
    text('Arterielle Hypertonie seit 2019')
    text('V.a. Diabetes mellitus Typ 2')
    y-=17;text('Entlassungsmedikation:',True,12,26)
    text('Metformin 500 mg 1-0-1 seit 10/2025')
    text('Pantoprazol 40 mg abgesetzt am 14.11.2025')
    text('Atorvastatin 20 mg 0-0-1 unverändert')
    y-=22;text('Mit freundlichen Grüßen',gap=23);text('Dr. Muster - fiktive Unterschrift')
    c.setFont('Helvetica',9);c.setFillColor(HexColor('#66746F'));c.drawString(45,42,'Clinical Capture - fictional fixture for source dates and structured summaries - Page 1')
    c.save()
    # Report only the artifact name, never extracted document text.
    print('Created fixtures/letters/letter_dates.pdf')


if __name__=='__main__':main()
