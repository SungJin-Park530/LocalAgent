import json
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[3]


def test_frontend_solution_section_offsets_and_fallback():
    node = shutil.which("node")
    typescript = ROOT / "frontend" / "node_modules" / "typescript"
    if node is None or not typescript.exists():
        pytest.skip("Node.js and frontend dependencies are required")
    script = r"""
const fs = require('fs');
const ts = require('./frontend/node_modules/typescript');
const source = fs.readFileSync('./frontend/src/components/cube/solutionSections.ts', 'utf8');
const code = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText;
const result = {exports: {}};
new Function('module', 'exports', code)(result, result.exports);
const group = result.exports.solutionSections;
const moves = ['R', 'U', "R'", 'F2'];
const sections = [{id: 'cross', title: 'Cross', moves: moves.slice(0, 2)}, {id: 'f2l', title: 'F2L', moves: moves.slice(2)}];
process.stdout.write(JSON.stringify({flat: group({moves}), grouped: group({moves, sections}), mismatch: group({moves, sections: [sections[1], sections[0]]})}));
"""
    result = subprocess.run([node, "-e", script], cwd=ROOT, text=True, encoding="utf-8", capture_output=True, check=True)
    output = json.loads(result.stdout)
    assert output["flat"] == [{"id": "ai-solution", "title": "AI 해법", "moves": ["R", "U", "R'", "F2"], "start": 0}]
    assert [section["start"] for section in output["grouped"]] == [0, 2]
    assert output["grouped"][1]["moves"] == ["R'", "F2"]
    assert output["mismatch"] == output["flat"]


def test_scrub_progress_boundaries_and_snapping():
    node = shutil.which("node")
    if node is None or not (ROOT / "frontend" / "node_modules" / "typescript").exists():
        pytest.skip("Node.js and frontend dependencies are required")
    script = r"""
const fs = require('fs');
const ts = require('./frontend/node_modules/typescript');
const source = fs.readFileSync('./frontend/src/components/cube/scrubProgress.ts', 'utf8');
const code = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText;
const result = {exports: {}};
new Function('module', 'exports', code)(result, result.exports);
const position = result.exports.scrubPosition;
process.stdout.write(JSON.stringify([-1, 0, 0.49, 0.5, 1, 1.75, 4, 5].map(value => position(value, 4))));
"""
    result = subprocess.run([node, "-e", script], cwd=ROOT, text=True, encoding="utf-8", capture_output=True, check=True)
    output = json.loads(result.stdout)
    assert [item["base"] for item in output] == [0, 0, 0, 0, 1, 1, 4, 4]
    assert [item["nearest"] for item in output] == [0, 0, 0, 1, 1, 2, 4, 4]
    assert [item["fraction"] for item in output] == pytest.approx([0, 0, 0.49, 0.5, 0, 0.75, 0, 0])