import json
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.services.cube_solver.env import MOVES, apply_move


ROOT = Path(__file__).resolve().parents[3]


def test_whole_rotations_match_backend_moves_and_projection_positions():
    node = shutil.which("node")
    if node is None or not (ROOT / "frontend" / "node_modules" / "typescript").exists():
        pytest.skip("Node.js and frontend dependencies are required")
    script = r"""
const fs = require('fs');
const ts = require('./frontend/node_modules/typescript');
const {Vector3, Quaternion} = require('./frontend/node_modules/three');
const source = fs.readFileSync('./frontend/src/components/cube/cubeGeometry.ts', 'utf8');
const code = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText;
const mod = {exports: {}};
new Function('module', 'exports', code)(mod, mod.exports);
const g = mod.exports;
const queue = [g.IDENTITY_ORIENTATION];
const seen = new Set([queue[0].join(',')]);
for (let index = 0; index < queue.length; index++) for (const move of ['x', 'y', 'z']) {
  const next = g.rotateOrientation(queue[index], move);
  if (!seen.has(next.join(','))) { seen.add(next.join(',')); queue.push(next); }
}
const entries = queue.map(orientation => ({orientation, moves: Object.fromEntries(g.FACES.flatMap(face => ['', "'", '2'].map(suffix => { const move = face + suffix; return [move, g.orientedMove(move, orientation, true)]; })))}));
const projection = g.FACES.flatMap(face => {
  const quaternion = new Quaternion().setFromUnitVectors(new Vector3(0, 0, 1), new Vector3(...g.FACE_NORMALS[face]));
  return Array.from({length: 9}, (_, index) => {
    const position = new Vector3(...g.stickerPosition(face, Math.floor(index / 3), index % 3));
    const local = position.clone().applyQuaternion(quaternion.clone().invert());
    const restored = new Vector3(local.x, local.y, local.z).applyQuaternion(quaternion);
    return position.distanceTo(restored);
  });
});
process.stdout.write(JSON.stringify({entries, projection}));
"""
    result = subprocess.run([node, "-e", script], cwd=ROOT, text=True, encoding="utf-8", capture_output=True, check=True)
    output = json.loads(result.stdout)
    assert len(output["entries"]) == 24
    assert max(output["projection"]) < 1e-10
    state = list(range(54))
    for entry in output["entries"]:
        orientation = entry["orientation"]
        assert sorted(orientation) == state
        displayed = [state[index] for index in orientation]
        for move in MOVES:
            canonical = apply_move(state, entry["moves"][move]).tolist()
            assert apply_move(displayed, move).tolist() == [canonical[index] for index in orientation]