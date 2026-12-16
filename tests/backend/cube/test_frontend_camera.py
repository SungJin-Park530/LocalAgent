import json
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[3]


def test_camera_reset_clears_orbit_controls_inertia():
    node = shutil.which("node")
    if node is None or not (ROOT / "frontend" / "node_modules" / "typescript").exists():
        pytest.skip("Node.js and frontend dependencies are required")
    script = r"""
const fs = require('fs');
const ts = require('./frontend/node_modules/typescript');
const { PerspectiveCamera } = require('./frontend/node_modules/three');
const { OrbitControls } = require('./frontend/node_modules/three-stdlib');
const source = fs.readFileSync('./frontend/src/components/cube/cameraView.ts', 'utf8');
const code = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText;
const mod = {exports: {}};
new Function('module', 'exports', code)(mod, mod.exports);
const camera = new PerspectiveCamera(36, 1, 0.1, 100);
camera.position.set(...mod.exports.CAMERA_POSITION);
const controls = new OrbitControls(camera);
controls.enableDamping = true;
controls.setAzimuthalAngle(controls.getAzimuthalAngle() + 1);
controls.target.set(2, 1, -3);
mod.exports.resetCameraView(controls);
const reset = camera.position.toArray();
for (let index = 0; index < 5; index++) controls.update();
process.stdout.write(JSON.stringify({reset, after: camera.position.toArray(), target: controls.target.toArray(), damping: controls.enableDamping}));
"""
    result = subprocess.run([node, "-e", script], cwd=ROOT, text=True, encoding="utf-8", capture_output=True, check=True)
    output = json.loads(result.stdout)
    assert output["reset"] == pytest.approx([5.4, 4.5, 6.5])
    assert output["after"] == pytest.approx(output["reset"])
    assert output["target"] == pytest.approx([0, 0, 0])
    assert output["damping"] is True


def test_frontend_solver_request_includes_method(client):
    node = shutil.which("node")
    if node is None or not (ROOT / "frontend" / "node_modules" / "typescript").exists():
        pytest.skip("Node.js and frontend dependencies are required")
    script = r"""
const fs = require('fs');
const ts = require('./frontend/node_modules/typescript');
const source = fs.readFileSync('./frontend/src/api/cube.ts', 'utf8');
const code = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText;
const mod = {exports: {}};
const request = (path, method, body) => { process.stdout.write(JSON.stringify({path, method, body})); };
new Function('module', 'exports', 'require', code)(mod, mod.exports, () => ({request}));
mod.exports.cubeApi.solve(Array.from({length: 54}, (_, index) => Math.floor(index / 9)), 'shortest');
"""
    result = subprocess.run([node, "-e", script], cwd=ROOT, text=True, encoding="utf-8", capture_output=True, check=True)
    request = json.loads(result.stdout)
    assert request["path"] == "/api/cube/solve"
    assert request["method"] == "POST"
    assert request["body"]["method"] == "shortest"
    response = client.post(request["path"], json=request["body"])
    assert response.status_code == 200
    assert response.json()["solved"] is True