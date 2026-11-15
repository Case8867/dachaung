"""Start a temporary local API, verify HTTP responses, then stop it."""
from pathlib import Path
import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.request

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix=".http-smoke-", dir=root) as folder:
    target = Path(folder).resolve()
    assert target.parent == root and target.name.startswith(".http-smoke-")
    env = dict(os.environ, DB_PATH=str(target / "test.sqlite"), HOST="127.0.0.1", PORT="18787")
    child = subprocess.Popen(
        ["node", str(root / "server/index.js")], cwd=root, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    try:
        ready = child.stdout.readline().strip()
        if "18787" not in ready:
            _, stderr = child.communicate(timeout=5)
            raise RuntimeError("Local API did not start: " + stderr)
        result = json.load(urllib.request.urlopen("http://127.0.0.1:18787/api/v1/health", timeout=5))
        assert result["code"] == 0 and result["data"]["status"] == "ok"
        try:
            urllib.request.urlopen("http://127.0.0.1:18787/api/v1/orders", timeout=5)
            raise AssertionError("Missing authentication check")
        except urllib.error.HTTPError as error:
            assert error.code == 401 and json.load(error)["code"] == 401
        print("HTTP smoke PASS: health response and authentication rejection")
    finally:
        if child.poll() is None:
            child.terminate()
        child.communicate(timeout=5)
