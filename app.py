from flask import Flask, render_template, jsonify, request
from pathlib import Path
import json, csv, io

ROOT = Path(__file__).resolve().parent
app = Flask(__name__)
DATA_FILE = ROOT / 'data' / 'training_reports.json'
RECORDS_FILE = ROOT / 'data' / 'current_year_records.json'

def read_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return fallback

@app.get('/')
def index():
    reports = read_json(DATA_FILE, [])
    return render_template('index.html', years=[r['year'] for r in reports])

@app.get('/api/reports')
def reports():
    return jsonify(read_json(DATA_FILE, []))


@app.get('/api/historical-summary')
def historical_summary():
    summary_file = ROOT / 'data' / 'historical_training_data.json'
    return jsonify(read_json(summary_file, {'metadata': {}, 'years': {}}))

@app.get('/api/current-records')
def current_records():
    return jsonify(read_json(RECORDS_FILE, []))

@app.post('/api/current-records')
def add_current_record():
    row = request.get_json(silent=True) or {}
    required = ['date','discipline','title','clientele','mode','venue']
    if any(not str(row.get(k, '')).strip() for k in required):
        return jsonify({'error':'Please complete all required fields.'}), 400
    try:
        for key in ('duration','male','female','sc','st'):
            row[key] = int(row.get(key, 0))
        row['total'] = int(row.get('total', row['male'] + row['female']))
    except (TypeError, ValueError):
        return jsonify({'error':'Participant and duration fields must be whole numbers.'}), 400
    if row['male'] + row['female'] != row['total']:
        return jsonify({'error':'Male + female participants must equal total participants.'}), 400
    if min(row['duration'],row['male'],row['female'],row['sc'],row['st']) < 0 or row['duration'] < 1:
        return jsonify({'error':'Please enter valid non-negative values and a duration of at least one day.'}), 400
    if row['sc'] + row['st'] > row['total']:
        return jsonify({'error':'SC + ST participants cannot exceed total participants. Check category overlap and source definitions.'}), 400
    records = read_json(RECORDS_FILE, [])
    row['id'] = max([r.get('id',0) for r in records] + [0]) + 1
    records.append(row)
    RECORDS_FILE.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
    return jsonify(row), 201

@app.delete('/api/current-records/<int:record_id>')
def delete_current_record(record_id):
    records = read_json(RECORDS_FILE, [])
    new_records = [r for r in records if r.get('id') != record_id]
    if len(new_records) == len(records):
        return jsonify({'error':'Record not found.'}), 404
    RECORDS_FILE.write_text(json.dumps(new_records, ensure_ascii=False, indent=2), encoding='utf-8')
    return jsonify({'ok':True})

if __name__ == '__main__':
    app.run(debug=True)
