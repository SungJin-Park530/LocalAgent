import json
import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from backend.services.cube_solver.env import FACES, MOVES, PERMUTATIONS, _stickers


ROOT = Path(__file__).resolve().parents[3]


def test_frontend_stickers_and_animations_match_backend():
    node = shutil.which("node")
    typescript = ROOT / "frontend" / "node_modules" / "typescript"
    if node is None or not typescript.exists():
        pytest.skip("Node.js and frontend dependencies are required")
    script = r"""
const fs = require('fs');
const ts = require('./frontend/node_modules/typescript');
const source = fs.readFileSync('./frontend/src/components/cube/cubeGeometry.ts', 'utf8');
const code = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText;
const geometry = {exports: {}};
new Function('module', 'exports', code)(geometry, geometry.exports);
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const faces = ['U', 'R', 'F', 'D', 'L', 'B'];
const normals = {'0,1,0': 'U', '1,0,0': 'R', '0,0,1': 'F', '0,-1,0': 'D', '-1,0,0': 'L', '0,0,-1': 'B'};
const indices = input.stickers.map(([position, normal]) => geometry.exports.stickerIndex(normals[normal.join(',')], position));
const rotations = Object.fromEntries(input.moves.map(move => [move, geometry.exports.rotationForMove(move)]));
const memberships = Object.fromEntries(faces.map(face => [face, input.stickers.map(([position]) => geometry.exports.faceAt(face, position))]));
process.stdout.write(JSON.stringify({indices, rotations, memberships}));
"""
    stickers = _stickers()
    result = subprocess.run(
        [node, "-e", script], cwd=ROOT, input=json.dumps({"stickers": stickers, "moves": MOVES}),
        text=True, capture_output=True, check=True,
    )
    geometry = json.loads(result.stdout)
    assert geometry["indices"] == list(range(54))
    lookup = {sticker: index for index, sticker in enumerate(stickers)}
    for move_index, move in enumerate(MOVES):
        rotation = geometry["rotations"][move]
        cosine = round(math.cos(rotation["angle"]))
        sine = round(math.sin(rotation["angle"]))
        matrices = {
            "x": ((1, 0, 0), (0, cosine, -sine), (0, sine, cosine)),
            "y": ((cosine, 0, sine), (0, 1, 0), (-sine, 0, cosine)),
            "z": ((cosine, -sine, 0), (sine, cosine, 0), (0, 0, 1)),
        }
        matrix = np.asarray(matrices[rotation["axis"]])
        permutation = list(range(54))
        for source, (position, normal) in enumerate(stickers):
            is_member = geometry["memberships"][move[0]][source]
            axis = np.asarray(stickers[FACES.index(move[0]) * 9][1])
            assert is_member == (np.asarray(position) @ axis == 1)
            if is_member:
                destination = lookup[(tuple(matrix @ position), tuple(matrix @ normal))]
                permutation[destination] = source
        assert permutation == PERMUTATIONS[move_index].tolist(), move