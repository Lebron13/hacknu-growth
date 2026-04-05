from flask import Flask, jsonify, send_file
import subprocess, time, json, os

app = Flask(__name__)

PROJECT_DIR = '/Users/damir/Downloads/hacknu-growth'
PYTHON = f'{PROJECT_DIR}/.venv/bin/python'

@app.route('/run-pipeline', methods=['POST'])
def run_pipeline():
    start = time.time()
    result = subprocess.run(
        [PYTHON, 'analysis/run_all.py'],
        capture_output=True, text=True,
        cwd=PROJECT_DIR
    )
    return jsonify({
        'success': result.returncode == 0,
        'runtime': round(time.time() - start, 1),
        'output': result.stdout[-500:],
        'error': result.stderr[-200:] if result.returncode != 0 else None
    })

@app.route('/check-spike', methods=['POST'])
def check_spike():
    result = subprocess.run(
        [PYTHON, 'analysis/analysis/spike_checker.py'],
        capture_output=True, text=True,
        cwd=PROJECT_DIR
    )
    try:
        return jsonify(json.loads(result.stdout))
    except:
        return jsonify({'spike_detected': False, 'error': result.stderr})

@app.route('/get-summary', methods=['POST'])
def get_summary():
    result = subprocess.run(
        [PYTHON, 'analysis/analysis/spike_checker.py', '--summary'],
        capture_output=True, text=True,
        cwd=PROJECT_DIR
    )
    try:
        return jsonify(json.loads(result.stdout))
    except:
        return jsonify({'error': result.stderr})

@app.route('/get-chart/<chart_name>', methods=['GET'])
def get_chart(chart_name):
    chart_path = os.path.join(PROJECT_DIR, 'analysis', 'output', 'charts', chart_name)
    if os.path.exists(chart_path):
        return send_file(chart_path, mimetype='image/png')
    return jsonify({'error': f'Not found: {chart_path}'}), 404

@app.route('/get-report', methods=['GET'])
def get_report():
    report_path = os.path.join(PROJECT_DIR, 'analysis', 'output', 'reports', 'playbook_analysis.md')
    if os.path.exists(report_path):
        return send_file(report_path, mimetype='text/markdown')
    return jsonify({'error': 'Report not found'}), 404

@app.route('/get-opportunity-score', methods=['POST'])
def get_opportunity_score():
    result = subprocess.run(
        [PYTHON, 'analysis/analysis/opportunity_score.py'],
        capture_output=True, text=True,
        cwd=PROJECT_DIR
    )
    try:
        return jsonify(json.loads(result.stdout))
    except:
        return jsonify({'error': result.stderr})

if __name__ == '__main__':
    app.run(port=5001, debug=True)
