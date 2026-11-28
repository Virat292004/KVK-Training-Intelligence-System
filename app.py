from flask import Flask, render_template, jsonify, request, send_file, abort
from pathlib import Path
from datetime import date
from io import BytesIO
import json
import os
import re
import certifi

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
try:
    from pymongo import MongoClient, ReturnDocument
except ImportError:
    MongoClient = ReturnDocument = None

ROOT = Path(__file__).resolve().parent
app = Flask(__name__)
DATA_FILE = ROOT / 'data' / 'training_reports.json'
RECORDS_FILE = ROOT / 'data' / 'current_year_records.json'
SUMMARY_FILE = ROOT / 'data' / 'historical_training_data.json'
TEMPLATE_FILE = ROOT / 'template_files' / 'Training format.docx'
CURRENT_REPORTING_YEAR = date.today().year
MONGODB_URI = os.getenv('MONGODB_URI', '').strip()
MONGODB_DB = os.getenv('MONGODB_DB', 'kvk_kalyani').strip() or 'kvk_kalyani'
_mongo_client = None

TABLE_INFO = {
    0: ('Farmers & farm women', 'On-campus'), 1: ('Rural youth', 'On-campus'),
    2: ('Extension personnel', 'On-campus'), 3: ('Farmers & farm women', 'Off-campus'),
    4: ('Rural youth', 'Off-campus'), 5: ('Extension personnel', 'Off-campus'),
    6: ('Farmers & farm women', 'Consolidated'), 7: ('Rural youth', 'Consolidated'),
    8: ('Extension personnel', 'Consolidated'),
}

def read_json(path, fallback):
    try: return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError): return fallback

def write_json(path, data): path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
def clean(value): return ' '.join(str(value or '').split()).strip()
def norm(value): return ''.join(ch.lower() for ch in clean(value) if ch.isalnum())

def records_collection():
    """Return MongoDB storage when configured; local JSON remains for local demos."""
    global _mongo_client
    if not MONGODB_URI:
        return None
    if MongoClient is None:
        raise RuntimeError('MongoDB support is not installed. Install requirements.txt before starting the app.')
    if _mongo_client is None:
        # Atlas requires TLS. Use certifi's current CA bundle explicitly so
        # Vercel's Python runtime can validate the Atlas certificate chain.
        _mongo_client = MongoClient(MONGODB_URI, tls=True, tlsCAFile=certifi.where(),
                                    serverSelectionTimeoutMS=10000, connectTimeoutMS=10000)
        _mongo_client.admin.command('ping')
    database = _mongo_client[MONGODB_DB]
    collection, settings = database['current_year_records'], database['_kvk_settings']
    # Copy the existing demonstration records only once, so a user can later
    # delete every record without the seed data returning.
    if not settings.find_one({'_id': 'current_records_seeded'}):
        initial = read_json(RECORDS_FILE, [])
        if initial: collection.insert_many(initial)
        settings.insert_one({'_id': 'current_records_seeded'})
        highest = max((int(row.get('id', 0)) for row in initial), default=0)
        database['_kvk_counters'].update_one({'_id': 'current_record_id'}, {'$max': {'value': highest}}, upsert=True)
    return collection

def load_current_records():
    collection = records_collection()
    if collection is None:
        return read_json(RECORDS_FILE, [])
    return [{key: value for key, value in row.items() if key != '_id'} for row in collection.find().sort('id', 1)]

def create_current_record(row):
    collection = records_collection()
    if collection is None:
        records = read_json(RECORDS_FILE, [])
        row['id'] = max([x.get('id', 0) for x in records] + [0]) + 1
        records.append(row); write_json(RECORDS_FILE, records)
        return row
    database = _mongo_client[MONGODB_DB]
    counter = database['_kvk_counters'].find_one_and_update(
        {'_id': 'current_record_id'}, {'$inc': {'value': 1}}, upsert=True, return_document=ReturnDocument.AFTER)
    row['id'] = counter['value']; collection.insert_one(dict(row)); return row

def remove_current_record(record_id):
    collection = records_collection()
    if collection is None:
        records = read_json(RECORDS_FILE, [])
        remaining = [row for row in records if row.get('id') != record_id]
        if len(remaining) == len(records): return False
        write_json(RECORDS_FILE, remaining); return True
    return collection.delete_one({'id': record_id}).deleted_count == 1

def storage_error_message(error):
    message = str(error)
    if 'SSL handshake' in message or 'TLS' in message:
        return 'MongoDB TLS connection failed. In Atlas, confirm the cluster is Active and add 0.0.0.0/0 to Network Access for this Vercel deployment.'
    if 'Authentication failed' in message or 'bad auth' in message.lower():
        return 'MongoDB authentication failed. Check the database username, password, and URL-encoding in MONGODB_URI.'
    return 'MongoDB connection failed. Check MONGODB_URI, MONGODB_DB, and Atlas Network Access.'

def canonical_clientele(value):
    value = clean(value).lower()
    if 'farmer' in value: return 'Farmers & farm women'
    if 'rural' in value: return 'Rural youth'
    if 'extension' in value: return 'Extension personnel'
    return clean(value)

def canonical_mode(value):
    value = clean(value).lower()
    if value.startswith('on'): return 'On-campus'
    if value.startswith('off'): return 'Off-campus'
    return clean(value)

def table_index(clientele, mode):
    pair = (canonical_clientele(clientele), canonical_mode(mode))
    return next((index for index, info in TABLE_INFO.items() if info == pair), None)

def is_total(label): return norm(label).startswith('total') or norm(label) == 'grandtotal'
def is_grand_total(label): return norm(label) == 'grandtotal'
def is_thematic_heading(label): return bool(re.match(r'^[IVX]+\.\s*', clean(label)))
def is_heading(label):
    text = clean(label)
    return is_thematic_heading(text) or text.startswith(('a)', 'b)', 'c)', 'd)', 'e)', 'f)', 'g)'))

ORANGE = 'F4A041'
PURPLE = 'C2A2C7'
BLUE = 'B7DEE8'

def set_word_cell_style(cell, fill='FFFFFF', bold=False):
    """Use the same report palette in every generated Word table."""
    properties = cell._tc.get_or_add_tcPr()
    shading = properties.find(qn('w:shd'))
    if shading is None:
        shading = OxmlElement('w:shd')
        properties.append(shading)
    shading.set(qn('w:fill'), fill)
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            run.font.color.rgb = RGBColor(0, 0, 0)
            run.font.bold = bold

def style_word_training_table(table, header_rows=3):
    for row_no, row in enumerate(table.rows):
        label = clean(row.cells[0].text) if row.cells else ''
        if row_no < header_rows:
            fill, bold = ORANGE, True
        elif is_grand_total(label):
            fill, bold = PURPLE, True
        elif is_total(label):
            fill, bold = 'FFFFFF', True
        elif is_thematic_heading(label):
            fill, bold = BLUE, True
        elif is_heading(label):
            fill, bold = 'FFFFFF', True
        else:
            fill, bold = 'FFFFFF', False
        for cell in row.cells:
            set_word_cell_style(cell, fill, bold)

def template_catalog():
    document = Document(TEMPLATE_FILE); tables = []
    for index, table in enumerate(document.tables):
        labels = [clean(row.cells[0].text) for row in table.rows]
        rows = [{'row': row_no, 'label': label, 'heading': is_heading(label)} for row_no, label in enumerate(labels[3:], 3) if label and not is_total(label)]
        tables.append({'index': index, 'labels': labels, 'rows': rows})
    return tables

CATALOG = template_catalog()

def option_tree(table_id):
    table = CATALOG[table_id]
    if table_id % 3 in (1, 2):
        return {'type': 'flat', 'programmes': [r for r in table['rows'] if not r['heading']]}
    areas, current_area, current_sub = [], None, None
    romans = ('I.', 'II.', 'III.', 'IV.', 'V.', 'VI.', 'VII.', 'VIII.', 'IX.', 'X.', 'XI.', 'XII.')
    for row in table['rows']:
        label = row['label']
        if label.startswith(romans):
            current_area = {'label': label, 'row': row['row'], 'programmes': [], 'subcategories': []}; areas.append(current_area); current_sub = None
        elif label.startswith(('a)', 'b)', 'c)', 'd)', 'e)', 'f)', 'g)')) and current_area:
            current_sub = {'label': label[3:] if len(label) > 3 else label, 'programmes': []}; current_area['subcategories'].append(current_sub)
        elif current_area:
            (current_sub['programmes'] if current_sub else current_area['programmes']).append(row)
    return {'type': 'hierarchical', 'areas': areas}

def response_options():
    result = {}
    for index in range(6):
        clientele, mode = TABLE_INFO[index]
        result.setdefault(clientele, {})[mode] = option_tree(index)
    return result

def participant_values(record):
    groups = record.get('participant_groups') or {}
    try:
        om, of = int(groups['other_male']), int(groups['other_female'])
        sm, sf = int(groups['sc_male']), int(groups['sc_female'])
        tm, tf = int(groups['st_male']), int(groups['st_female'])
    except (KeyError, TypeError, ValueError): return None
    if min(om, of, sm, sf, tm, tf) < 0: return None
    try: courses = int(record.get('course_count', record.get('duration', 1)))
    except (TypeError, ValueError): courses = 1
    return [max(courses, 1), om, of, om+of, sm, sf, sm+sf, tm, tf, tm+tf, om+sm+tm, of+sf+tf, om+of+sm+sf+tm+tf]

def record_issue(record):
    missing = []
    if table_index(record.get('clientele'), record.get('mode')) is None: missing.append('a supported clientele and on/off-campus mode')
    if record.get('template_row') is None: missing.append('a template programme row')
    if participant_values(record) is None: missing.append('Male/Female counts for Other, SC and ST')
    if record.get('is_custom_programme') and not clean(record.get('specified_programme')): missing.append('the custom programme title')
    return missing

def report_issues(records=None):
    records = records if records is not None else load_current_records()
    return [{'id': r.get('id'), 'title': r.get('title', 'Untitled'), 'missing': record_issue(r)} for r in records if record_issue(r)]

def report_label_for(record, table_id):
    labels = CATALOG[table_id]['labels']; desired = clean(record.get('template_label') or record.get('title'))
    source_row = record.get('template_row')
    if record.get('is_custom_programme') and isinstance(source_row, int) and source_row < len(labels):
        if norm(labels[source_row]).startswith('other'):
            return source_row
    direct = next((i for i, label in enumerate(labels) if norm(label) == norm(desired)), None)
    if direct is not None: return direct
    if record.get('is_custom_programme'):
        candidates = [i for i, label in enumerate(labels) if norm(label) in ('other', 'others')]
        if candidates: return candidates[0]
        return next((i for i, label in enumerate(labels) if 'othersplspecify' in norm(label)), None)
    return None

def values_for_table(table_id, records):
    labels = CATALOG[table_id]['labels']; values = {i: [0]*13 for i in range(3, len(labels))}; clientele, mode = TABLE_INFO[table_id]
    for record in records:
        if record_issue(record) or canonical_clientele(record.get('clientele')) != clientele: continue
        if mode != 'Consolidated' and canonical_mode(record.get('mode')) != mode: continue
        row, counts = report_label_for(record, table_id), participant_values(record)
        if row is not None and counts is not None: values[row] = [a+b for a,b in zip(values[row], counts)]
    leaf_rows = [i for i in range(3, len(labels)) if not is_total(labels[i]) and (not is_heading(labels[i]) or 'othersplspecify' in norm(labels[i]))]
    for i in range(3, len(labels)):
        label = labels[i]
        if norm(label) == 'grandtotal': child_rows = leaf_rows
        elif norm(label).startswith('totalag'):
            start = next((x for x in range(i-1, 2, -1) if clean(labels[x]).startswith('II. Horticulture')), 3); child_rows = [x for x in leaf_rows if start < x < i]
        elif is_total(label):
            start = max([x for x in range(3, i) if is_heading(labels[x])] or [2]); child_rows = [x for x in leaf_rows if start < x < i]
        else: continue
        values[i] = [sum(values[x][col] for x in child_rows) for col in range(13)]
    return values

def fill_docx_report(records, title, supplied_values=None):
    document = Document(TEMPLATE_FILE); paragraph = document.paragraphs[0].insert_paragraph_before(title); paragraph.runs[0].bold = True; paragraph.runs[0].font.color.rgb = RGBColor(0, 0, 0)
    for table_id, table in enumerate(document.tables):
        for row_no, counts in (supplied_values[table_id] if supplied_values else values_for_table(table_id, records)).items():
            # Keep unused template rows genuinely blank, as in the supplied
            # Word format. A populated row still shows its zero sub-counts.
            if not any(counts):
                continue
            cells = table.rows[row_no].cells
            # The template's extended headers are retained; values are written once.
            for column, value in enumerate(counts, 1):
                if column < len(cells): cells[column].text = str(value)
        style_word_training_table(table)
    stream = BytesIO(); document.save(stream); stream.seek(0); return stream

def make_excel_report(records, title, supplied_values=None):
    workbook = Workbook(); workbook.remove(workbook.active)
    thin = Side(style='thin', color='B8C9CD'); border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill('solid', fgColor=ORANGE); heading_fill = PatternFill('solid', fgColor=BLUE); total_fill = PatternFill('solid', fgColor=PURPLE)
    headers = ['Thematic Area','No. of Courses','Other','','','SC','','','ST','','','Grand Total','','']; subheaders = ['','','M','F','T','M','F','T','M','F','T','M','F','T']
    for table_id in range(9):
        clientele, mode = TABLE_INFO[table_id]; ws = workbook.create_sheet(f'{table_id+1} {clientele[:9]} {mode[:3]}')
        ws.merge_cells('A1:N1'); ws['A1'] = f'{title} — {clientele} — {mode}'; ws['A1'].font = Font(bold=True, size=13, color='17324D'); ws['A1'].alignment = Alignment(horizontal='center')
        ws.append(headers); ws.append(subheaders)
        for start,end in ((3,5),(6,8),(9,11),(12,14)): ws.merge_cells(start_row=2,start_column=start,end_row=2,end_column=end)
        ws.merge_cells('A2:A3'); ws.merge_cells('B2:B3')
        for cell in ws[2]+ws[3]: cell.font=Font(bold=True,color='000000'); cell.fill=header_fill; cell.border=border; cell.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
        values = supplied_values[table_id] if supplied_values else values_for_table(table_id, records)
        for row_no, label in enumerate(CATALOG[table_id]['labels'][3:], 3):
            r = row_no+1; ws.cell(r,1,label)
            counts = values.get(row_no, [0] * 13)
            # Template rows with no saved programme stay empty. This avoids
            # presenting unreported rows as if they had a confirmed zero.
            for col, value in enumerate(counts, 2):
                ws.cell(r, col, value if any(counts) else '')
            for cell in ws[r]: cell.border=border; cell.alignment=Alignment(vertical='center',wrap_text=True); cell.font=Font(color='000000')
            if is_thematic_heading(label):
                for cell in ws[r]: cell.fill=heading_fill; cell.font=Font(bold=True,color='000000')
            elif is_heading(label):
                for cell in ws[r]: cell.font=Font(bold=True,color='000000')
            elif is_grand_total(label):
                for cell in ws[r]: cell.fill=total_fill; cell.font=Font(bold=True,color='000000')
            elif is_total(label):
                for cell in ws[r]: cell.font=Font(bold=True,color='000000')
        ws.freeze_panes='C4'; ws.sheet_view.showGridLines=False; ws.column_dimensions['A'].width=47; ws.column_dimensions['B'].width=13
        for col in range(3,15): ws.column_dimensions[get_column_letter(col)].width=11
    stream=BytesIO(); workbook.save(stream); stream.seek(0); return stream

def historical_rows(year):
    report = next((item for item in read_json(DATA_FILE, []) if int(item.get('year', 0)) == year), None)
    if not report: return None
    rows=[]
    for section in report.get('sections',[]):
        for table in section.get('tables',[]):
            for row in table: rows.append([section.get('group',''),section.get('pdf_page',''),*row])
        for line in section.get('lines',[]): rows.append([section.get('group',''),section.get('pdf_page',''),line])
    return rows

def historical_template_values(year):
    """Map safely recognisable extracted historical rows onto the supplied template."""
    report = next((item for item in read_json(DATA_FILE, []) if int(item.get('year', 0)) == year), None)
    values = [{row: [0] * 13 for row in range(3, len(CATALOG[table]['labels']))} for table in range(9)]
    if not report: return values
    group_table = {'a': 0, 'b': 1, 'c': 2, 'd': 3, 'e': 4, 'f': 5}
    current_table = None
    def mapped_row(table_id, label):
        label_key = norm(label)
        candidates = CATALOG[table_id]['labels']
        direct = next((i for i, item in enumerate(candidates) if norm(item) == label_key), None)
        if direct is not None: return direct
        if label_key.startswith('others'):
            return next((i for i, item in enumerate(candidates) if norm(item) in ('others', 'other')), None)
        close = [i for i, item in enumerate(candidates) if len(norm(item)) > 7 and (norm(item) in label_key or label_key in norm(item))]
        return close[0] if len(close) == 1 else None
    for section in report.get('sections', []):
        group = clean(section.get('group')).lower()
        if group[:1] in group_table: current_table = group_table[group[:1]]
        if group.startswith('g)'): current_table = None
        for raw in section.get('lines', []):
            text = clean(raw); lower = text.lower()
            if group.startswith('g)'):
                if 'farmers' in lower and ('farm women' in lower or 'farmwomen' in lower): current_table = 6
                elif 'rural youth' in lower: current_table = 7
                elif 'extension personnel' in lower: current_table = 8
            if current_table is None: continue
            parts = text.split(); numbers = []
            while parts and re.fullmatch(r'\d[\d,]*', parts[-1]): numbers.insert(0, int(parts.pop().replace(',', '')))
            if len(numbers) < 13: continue
            row = mapped_row(current_table, ' '.join(parts))
            if row is not None:
                counts = numbers[-13:]
                values[current_table][row] = [a + b for a, b in zip(values[current_table][row], counts)]
    # retain source figures on leaf rows and calculate subtotals consistently.
    for table_id in range(9):
        labels = CATALOG[table_id]['labels']; leaf = [i for i in range(3, len(labels)) if not is_total(labels[i]) and not is_heading(labels[i])]
        for i, label in enumerate(labels[3:], 3):
            if norm(label) == 'grandtotal': children = leaf
            elif norm(label).startswith('totalag'):
                start = next((x for x in range(i-1, 2, -1) if clean(labels[x]).startswith('II. Horticulture')), 3); children = [x for x in leaf if start < x < i]
            elif is_total(label):
                start = max([x for x in range(3, i) if is_heading(labels[x])] or [2]); children = [x for x in leaf if start < x < i]
            else: continue
            values[table_id][i] = [sum(values[table_id][x][col] for x in children) for col in range(13)]
    return values

def historical_report_totals(year):
    """Use the printed A-F training totals, not template-name matching, for analytics."""
    report = next((item for item in read_json(DATA_FILE, []) if int(item.get('year', 0)) == year), None)
    totals = {letter: [0] * 13 for letter in 'ABCDEF'}
    if not report: return totals
    grouped = {letter: [] for letter in totals}
    for section in report.get('sections', []):
        letter = clean(section.get('group'))[:1].upper()
        if letter in grouped: grouped[letter].extend(section.get('lines', []))
    for letter, lines in grouped.items():
        for raw in lines:
            text = clean(raw); parts = text.split(); values = []
            while parts and re.fullmatch(r'\d[\d,]*', parts[-1]): values.insert(0, int(parts.pop().replace(',', '')))
            if len(values) >= 13 and re.match(r'^total\b', ' '.join(parts), re.I): totals[letter] = values[-13:]
    return totals

def normalise_historical_values(values, order):
    """Return source values in the app's fixed Other, SC, ST order."""
    source = {category: values[1 + index * 3:4 + index * 3] for index, category in enumerate(order)}
    return [values[0], *source.get('Other', [0, 0, 0]), *source.get('SC', [0, 0, 0]),
            *source.get('ST', [0, 0, 0]), *values[10:13]]

def historical_mode_totals(year):
    """Use the last reported total in each A-F source table for mode filters."""
    result = {letter: None for letter in 'ABCDEF'}
    for group in historical_source_groups(year):
        letter = group['name'][:1].upper()
        if letter not in result:
            continue
        total = next((values for label, values in reversed(group['rows'])
                      if values is not None and re.match(r'^(?:grand\s*)?total', label, re.I)), None)
        if total is not None:
            result[letter] = normalise_historical_values(total, group['order'])
    return result

def historical_source_groups(year):
    report = next((item for item in read_json(DATA_FILE, []) if int(item.get('year', 0)) == year), None)
    if not report: return []
    groups = []
    consolidated_finished = False
    vocational_finished = False
    for section in report.get('sections', []):
        name = clean(section.get('group')); letter = name[:1].upper()
        if letter not in 'ABCDEFGHI': continue
        # The PDF text extraction retains the previous section label on later
        # pages. Do not append Annexure/extension pages to the consolidated
        # training table, or sponsored/extension pages to vocational training.
        section_text = ' '.join(clean(line) for line in section.get('lines', []))
        if letter == 'G' and 'please furnish the details of training programmes as annexure' in section_text.lower():
            consolidated_finished = True
        if letter == 'H' and (re.search(r'\bI\)\s*Sponsored Training', section_text, re.I) or re.search(r'\b3\.4\b', section_text)):
            vocational_finished = True
        if (letter == 'G' and consolidated_finished) or (letter == 'H' and vocational_finished):
            continue
        group = next((item for item in groups if item['name'] == name), None)
        new_group = group is None
        if not group: group = {'name': name, 'order': ['Other', 'SC', 'ST'], 'rows': []}; groups.append(group)
        # A PDF page can begin with the last lines of the previous A-F table
        # while its page label has already changed to the next clientele.
        # In 2024, the printed A) GRAND TOTAL 9 appears at the top of the
        # first B) page. Move only that carried numeric total back to A).
        previous_group = groups[-2] if new_group and letter in 'BCDEF' and len(groups) > 1 else None
        current_table_started = previous_group is None
        for raw in section.get('lines', []):
            text = clean(raw); parts = text.split(); values = []
            target_group = group
            if not current_table_started:
                if re.match(rf'^{letter}\)', text, re.I):
                    current_table_started = True
                    continue
                # Preserve every data row on the carried-over page. The next
                # clientele heading marks where the real current table begins.
                target_group = previous_group
            order_match = re.search(r'Other\s+(SC|ST)\s+(ST|SC)', text, re.I)
            if order_match:
                target_group['order'] = ['Other', order_match.group(1).upper(), order_match.group(2).upper()]
                continue
            # A few PDF extractions carry the final Farmers/Farm Women heading
            # onto the following Rural Youth or Extension Personnel page.
            # It is not a row in those flat report tables.
            if letter in 'BCEF' and re.match(r'^XII\.\s*Others?\s*\(Pl\.?\s*Specify\)', text, re.I):
                continue
            while parts and re.fullmatch(r'\d[\d,]*', parts[-1]): values.insert(0, int(parts.pop().replace(',', '')))
            if len(values) >= 13:
                target_group['rows'].append((' '.join(parts), values[-13:]))
            elif text and not re.match(r'^(?:No\.|Thematic Area|Courses|M F T|3\.3)', text, re.I):
                target_group['rows'].append((text, None))
    # The reports generally call the final group figure simply "Total".
    # Add an explicit GRAND TOTAL copy only when a printed Grand Total is absent.
    for group in groups:
        # A stray page heading may say "Grand Total" without containing a
        # numeric row.  Only a printed numeric Grand Total suppresses the
        # verified copy of the final Total.
        has_grand = any(values is not None and re.match(r'^grand\s*total', label, re.I)
                        for label, values in group['rows'])
        final_total = next(((label, values) for label, values in reversed(group['rows'])
                            if values is not None and re.match(r'^total\b', label, re.I)), None)
        if final_total and not has_grand:
            group['rows'].append(('GRAND TOTAL', list(final_total[1])))
    return groups

@app.get('/api/historical-analytics/<int:year>')
def historical_analytics(year):
    return jsonify({'year': year, 'groups': historical_mode_totals(year)})

@app.get('/')
def index(): return render_template('index.html', years=[r['year'] for r in read_json(DATA_FILE, [])], current_year=CURRENT_REPORTING_YEAR)
@app.get('/api/reports')
def reports(): return jsonify(read_json(DATA_FILE, []))
@app.get('/api/historical-summary')
def historical_summary(): return jsonify(read_json(SUMMARY_FILE, {'metadata':{},'years':{}}))
@app.get('/api/template-options')
def template_options(): return jsonify(response_options())
@app.get('/api/historical-template/<int:year>')
def historical_template(year):
    if historical_rows(year) is None: abort(404)
    values = historical_template_values(year)
    return jsonify({'year': year, 'tables': [
        {'id': table_id, 'clientele': TABLE_INFO[table_id][0], 'mode': TABLE_INFO[table_id][1],
         'rows': [{'label': label, 'values': values[table_id][row]} for row, label in enumerate(CATALOG[table_id]['labels'][3:], 3)]}
        for table_id in range(9)
    ]})
@app.get('/api/current-report-issues')
def current_report_issues(): return jsonify(report_issues())
@app.get('/api/current-records')
def current_records():
    try: rows=load_current_records()
    except Exception as error: return jsonify({'error': storage_error_message(error)}), 503
    for row in rows: row['report_issue']=record_issue(row)
    return jsonify(rows)

@app.post('/api/current-records')
def add_current_record():
    row=request.get_json(silent=True) or {}; required=['clientele','mode','course_count','template_label']
    if any(not clean(row.get(k)) for k in required): return jsonify({'error':'Please complete the required training, clientele, mode and venue fields.'}),400
    table_id=table_index(row.get('clientele'),row.get('mode'))
    if table_id is None: return jsonify({'error':'The template supports Farmers & farm women, Rural youth or Extension personnel using On-campus or Off-campus.'}),400
    try:
        row['course_count']=int(row['course_count']); groups={key:int((row.get('participant_groups') or {}).get(key,0)) for key in ('other_male','other_female','sc_male','sc_female','st_male','st_female')}
    except (TypeError,ValueError): return jsonify({'error':'All six participant counts must be whole numbers.'}),400
    if row['course_count']<1 or min(groups.values())<0: return jsonify({'error':'No. of courses must be at least one and counts cannot be negative.'}),400
    if row.get('is_custom_programme') and not clean(row.get('specified_programme')): return jsonify({'error':'Specify programme is required when Other is selected.'}),400
    valid_rows={x['row']:x['label'] for x in CATALOG[table_id]['rows'] if not x['heading'] or 'othersplspecify' in norm(x['label'])}
    selected_row = int(row.get('template_row', -1))
    if selected_row not in valid_rows: return jsonify({'error':'Choose a programme from the template list.'}),400
    if row.get('is_custom_programme') and not (norm(valid_rows[selected_row]).startswith('other') or 'othersplspecify' in norm(valid_rows[selected_row])):
        return jsonify({'error':'A custom title can only be entered under an Other / Others template row.'}),400
    row['participant_groups']=groups; row['clientele']=canonical_clientele(row['clientele']); row['mode']=canonical_mode(row['mode']); row['template_table']=table_id
    if row.get('is_custom_programme'): row['template_row']=int(row['template_row']); row['template_label']=valid_rows[row['template_row']]; row['title']=clean(row['specified_programme'])
    else: row['template_row']=int(row['template_row']); row['template_label']=valid_rows[row['template_row']]; row['title']=row['template_label']
    counts=participant_values(row); row['male']=counts[10]; row['female']=counts[11]; row['total']=counts[12]
    try: create_current_record(row)
    except Exception as error: return jsonify({'error': storage_error_message(error)}), 503
    row['report_issue']=[]
    return jsonify(row),201

@app.delete('/api/current-records/<int:record_id>')
def delete_current_record(record_id):
    try: deleted=remove_current_record(record_id)
    except Exception as error: return jsonify({'error': storage_error_message(error)}), 503
    if not deleted: return jsonify({'error':'Record not found.'}),404
    return jsonify({'ok':True})

@app.get('/download/current-report.xlsx')
def download_current_excel():
    return send_file(make_excel_report(load_current_records(),f'KVK Kalyani Training Report {CURRENT_REPORTING_YEAR}'),as_attachment=True,download_name=f'KVK-Kalyani-Training-Report-{CURRENT_REPORTING_YEAR}.xlsx',mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
@app.get('/download/current-report.docx')
def download_current_word():
    return send_file(fill_docx_report(load_current_records(),f'KVK Kalyani Training Report {CURRENT_REPORTING_YEAR}'),as_attachment=True,download_name=f'KVK-Kalyani-Training-Report-{CURRENT_REPORTING_YEAR}.docx',mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
@app.get('/reports/<int:year>/download')
def download_annual_report(year):
    file=ROOT/'reports'/f'Annual-Report-{year}.pdf'
    if not file.is_file(): abort(404)
    return send_file(file,as_attachment=True,download_name=file.name,mimetype='application/pdf')
@app.get('/download/historical/<int:year>.xlsx')
def download_historical_excel(year):
    groups = historical_source_groups(year)
    if not groups: abort(404)
    book=Workbook(); book.remove(book.active); thin=Side(style='thin',color='B8C9CD'); border=Border(left=thin,right=thin,top=thin,bottom=thin); header_fill=PatternFill('solid',fgColor=ORANGE); heading_fill=PatternFill('solid',fgColor=BLUE); total_fill=PatternFill('solid',fgColor=PURPLE)
    for index, group in enumerate(groups, 1):
        sheet=book.create_sheet(f'{index} {group["name"][:24]}'); sheet.append([f'Nadia KVK Annual Report {year} — {group["name"]}']); sheet.merge_cells('A1:N1'); sheet['A1'].font=Font(bold=True,size=12)
        sheet.append(['Thematic Area','No. of Courses',group['order'][0],'','',group['order'][1],'','',group['order'][2],'','','Grand Total','','']); sheet.append(['','', 'M','F','T','M','F','T','M','F','T','M','F','T'])
        for start,end in ((3,5),(6,8),(9,11),(12,14)): sheet.merge_cells(start_row=2,start_column=start,end_row=2,end_column=end)
        sheet.merge_cells('A2:A3'); sheet.merge_cells('B2:B3')
        for cell in sheet[2]+sheet[3]: cell.font=Font(bold=True,color='000000'); cell.fill=header_fill; cell.border=border; cell.alignment=Alignment(horizontal='center',vertical='center')
        for label, values in group['rows']:
            # Keep every report row on the same 14-column grid. Blank numeric
            # fields mean no reported value and are displayed as zero.
            sheet.append([label, *(values if values is not None else [0] * 13)])
            for cell in sheet[sheet.max_row]: cell.border=border; cell.font=Font(color='000000')
            if is_thematic_heading(label):
                for cell in sheet[sheet.max_row]: cell.fill=heading_fill
            elif values is None or re.match(r'^[a-z]\)', label, re.I):
                for cell in sheet[sheet.max_row]: cell.font=Font(bold=True,color='000000')
            if re.match(r'^grand\s*total', label, re.I):
                for cell in sheet[sheet.max_row]: cell.fill=total_fill; cell.font=Font(bold=True,color='000000')
            elif re.match(r'^total', label, re.I):
                for cell in sheet[sheet.max_row]: cell.font=Font(bold=True,color='000000')
        sheet.column_dimensions['A'].width=48
        for col in range(2,15): sheet.column_dimensions[get_column_letter(col)].width=11
        sheet.freeze_panes='C4'
    stream=BytesIO(); book.save(stream); stream.seek(0)
    return send_file(stream,as_attachment=True,download_name=f'KVK-Historical-Training-Report-{year}.xlsx',mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
@app.get('/download/historical/<int:year>.docx')
def download_historical_word(year):
    groups = historical_source_groups(year)
    if not groups: abort(404)
    document=Document(); document.add_heading(f'Nadia KVK Annual Report {year} Training Details',0)
    for group in groups:
        document.add_heading(group['name'],1); table=document.add_table(rows=2,cols=14); table.style='Table Grid'
        headers=['Thematic Area','No. of Courses',group['order'][0],'','',group['order'][1],'','',group['order'][2],'','','Grand Total','','']
        for cell,text in zip(table.rows[0].cells,headers): cell.text=text
        for cell,text in zip(table.rows[1].cells,['','', 'M','F','T','M','F','T','M','F','T','M','F','T']): cell.text=text
        for label,values in group['rows']:
            cells=table.add_row().cells; cells[0].text=label
            for cell,value in zip(cells[1:],values if values is not None else [0] * 13): cell.text=str(value)
        style_word_training_table(table, header_rows=2)
        document.add_paragraph()
    stream=BytesIO(); document.save(stream); stream.seek(0)
    return send_file(stream,as_attachment=True,download_name=f'KVK-Historical-Training-Report-{year}.docx',mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document')

if __name__=='__main__': app.run(debug=True)
