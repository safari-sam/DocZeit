"""Extract only explicitly labelled document dates, never infer clinical onset dates."""
import re
from datetime import date

def document_date(pages):
    dates=set()
    pattern=r'(?:Entlassungsbericht|Entlassungsbrief|Arztbrief|Bericht|Brief|Dokument|Datum)(?:\s+(?:vom|am))?\s*:?\s*(\d{1,2})\.(\d{1,2})\.(\d{4})'
    for page in pages:
        for line in page.lines:
            for day,month,year in re.findall(pattern,line.text,re.I):
                try: dates.add(date(int(year),int(month),int(day)).isoformat())
                except ValueError: pass
    return next(iter(dates)) if len(dates)==1 else None
