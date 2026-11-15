"""Validate JS/JSON and optionally compile using installed WeChat native tools."""
from pathlib import Path
import argparse
import json
import subprocess
import sys

parser = argparse.ArgumentParser()
parser.add_argument('--compiler-dir', type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
errors = []
scripts = [p for folder in ['miniprogram', 'server', 'tests'] for p in (root / folder).rglob('*.js')]
for file in scripts:
    result = subprocess.run(['node', '--check', str(file)], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if result.returncode:
        errors.append((str(file.relative_to(root)), result.stderr))
for file in (root / 'miniprogram').rglob('*.json'):
    try:
        json.loads(file.read_text(encoding='utf-8-sig'))
    except ValueError as error:
        errors.append((str(file.relative_to(root)), str(error)))
if args.compiler_dir:
    for extension, executable in [('.wxml', 'wcc.exe'), ('.wxss', 'wcsc.exe')]:
        files = [str(p.relative_to(root / 'miniprogram')) for p in (root / 'miniprogram').rglob('*' + extension)]
        result = subprocess.run([str(args.compiler_dir / executable), *files], cwd=root / 'miniprogram', capture_output=True)
        if result.returncode:
            errors.append((executable, result.stderr.decode('utf-8', errors='replace')))
        else:
            print(executable, 'PASS:', len(files), 'files')
print('JS/JSON checks:', 'PASS' if not errors else 'FAIL', '(' + str(len(scripts)) + ' scripts)')
for file, error in errors:
    print(file, error)
sys.exit(bool(errors))
