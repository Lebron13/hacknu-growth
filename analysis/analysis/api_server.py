from flask import Flask, jsonify
import subprocess, time, json

app = Flask(__name__)

@app.route('/run-pipeline', methods=['POST'])
def run_pipeline():
    start = time.time()
    result = subprocess.run(
        ['python', 'analysis/run_all.py'],
        capture_output=True, text=True,
        cwd='/Users/damir/Downloads/hacknu-growth'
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
        ['python', 'analysis/spike_checker.py'],
        capture_output=True, text=True,
        cwd='/Users/damir/Downloads/hacknu-growth'
    )
    try:
        return jsonify(json.loads(result.stdout))
    except:
        return jsonify({'spike_detected': False, 'error': result.stderr})

@app.route('/get-summary', methods=['POST'])
def get_summary():
    result = subprocess.run(
        ['python', 'analysis/spike_checker.py', '--summary'],
        capture_output=True, text=True,
        cwd='/Users/damir/Downloads/hacknu-growth'
    )
    try:
        return jsonify(json.loads(result.stdout))
    except:
        return jsonify({'error': result.stderr})

if __name__ == '__main__':
    app.run(port=5000, debug=True)
