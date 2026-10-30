"""Extract training-related page text from annual-report PDFs into the app's JSON format.
Usage: python scripts/extract_reports.py --reports ./reports --output data/training_reports.json
Place PDFs in reports/ and name them with their year, e.g. Annual-Report-2020.pdf.
"""
import argparse, json, re, subprocess
from pathlib import Path

def extract(path, year):
    result=subprocess.run(['pdftotext','-layout',str(path),'-'],check=True,capture_output=True,text=True)
    pages=result.stdout.split('\f')
    start=next((i for i,p in enumerate(pages) if '3.3 Achievements on Training' in p or '3.3 Achievement on Training' in p or ('A) Farmers and farm women' in p and i>20)),None)
    if start is None: start=next((i for i,p in enumerate(pages) if 'A) Farmers and farm women' in p),0)
    end=next((i for i in range(start+1,len(pages)) if re.search(r'3\.4(?:\.|\s).*extension activities',pages[i],re.I)),len(pages))
    sections=[]; group='Training tables'
    for idx in range(start,end):
        lines=[re.sub(r'\s+',' ',ln).strip() for ln in pages[idx].splitlines() if ln.strip()]
        cleaned=[]
        for line in lines:
            if re.fullmatch(r'\d{1,3}',line) or line.lower().startswith('nadia kvk annual report') or line.lower().startswith('annual report 202'): continue
            if 'No. of Participants' in line and 'Thematic Area' in line: continue
            if line=='Thematic Area': continue
            cleaned.append(line)
        if not cleaned: continue
        for line in cleaned:
            if re.match(r'^[A-G]\)\s',line,re.I) or 'Consolidated table' in line or 'Vocational training' in line:
                group=line
        sections.append({'pdf_page':idx+1,'printed_page':idx+1,'group':group,'lines':cleaned})
    return {'year':year,'source_file':path.name,'sections':sections}

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--reports',default='reports');ap.add_argument('--output',default='data/training_reports.json');args=ap.parse_args()
    folder=Path(args.reports); out=[]
    for p in sorted(folder.glob('*.pdf')):
        m=re.search(r'(20\d{2})',p.name)
        if not m: print('Skipping file without year in name:',p.name); continue
        out.append(extract(p,int(m.group(1))))
    Path(args.output).parent.mkdir(parents=True,exist_ok=True);Path(args.output).write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Wrote',len(out),'reports to',args.output)
