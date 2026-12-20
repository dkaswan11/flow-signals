#!/usr/bin/env node
// PROPOSED (not installed). Stop hook that runs a repo's real checks before Claude may finish.
// Node port of the guide's on-stop.sh ("Run your checks in a hook"), because on this Windows
// machine `bash` on PATH can resolve to WSL and `make` is not installed.
//
// Install per repo:  <repo>/.claude/hooks/on-stop.js  +  <repo>/.claude/hooks/stop-checks.json
// Wire in <repo>/.claude/settings.json:
//   "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "node",
//      "args": ["${CLAUDE_PROJECT_DIR}/.claude/hooks/on-stop.js"], "timeout": 600}]}]}
//
// Exit codes (Claude Code): 0 = Claude may stop; 2 = checks failed, stderr goes back to Claude.
// Gives up after 3 failing tries per session (prints a systemMessage, exits 0) so a check that can
// never pass does not keep a session busy. Set CLAUDE_STOP_CHECKS=0 to skip (e.g. quick Q&A chats).
'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const MAX_TRIES = 3;
const TAIL_LINES = 80;
const TAIL_CHARS = 8000;

function readStdin() {
  try { return JSON.parse(fs.readFileSync(0, 'utf8') || '{}'); } catch { return {}; }
}

function pythonFor(root) {
  const win = path.join(root, '.venv', 'Scripts', 'python.exe');
  const nix = path.join(root, '.venv', 'bin', 'python');
  if (fs.existsSync(win)) return win;
  if (fs.existsSync(nix)) return nix;
  return process.platform === 'win32' ? 'python' : 'python3';
}

function main() {
  if (process.env.CLAUDE_STOP_CHECKS === '0') process.exit(0);
  const input = readStdin();
  const root = process.env.CLAUDE_PROJECT_DIR || input.cwd || process.cwd();
  const repoCfg = path.join(root, '.claude', 'hooks', 'stop-checks.json');
  let cfg;
  if (process.argv.includes('--global')) {
    // Global dispatcher (wired in ~/.claude/settings.json). Steps aside when the repo carries its
    // own hook; otherwise looks the project up in ~/.claude/hooks/stop-checks.json by path.
    // (.cjs is used in projects whose package.json says "type": "module", e.g. dkare-website)
    if (['on-stop.js', 'on-stop.cjs'].some((f) => fs.existsSync(path.join(root, '.claude', 'hooks', f)))) process.exit(0);
    const mapPath = path.join(os.homedir(), '.claude', 'hooks', 'stop-checks.json');
    const key = path.resolve(root).replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase();
    let map = {};
    try { map = JSON.parse(fs.readFileSync(mapPath, 'utf8')).projects || {}; } catch { process.exit(0); }
    const hit = Object.keys(map).find((k) => k.replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase() === key);
    if (!hit) process.exit(0);
    cfg = map[hit];
  } else {
    if (!fs.existsSync(repoCfg)) {
      process.stderr.write(`on-stop: ${repoCfg} is missing.\n`);
      console.log('Checks failed');
      process.exit(2);
    }
    cfg = JSON.parse(fs.readFileSync(repoCfg, 'utf8'));
  }
  const py = pythonFor(root);
  const triesFile = path.join(os.tmpdir(), `claude-check-tries-${(input.session_id || 'nosession').replace(/[^\w-]/g, '')}-${path.basename(root)}`);

  const failures = [];
  let log = '';
  // Each entry is ["prog", "arg", ...] or {"cmd": [...], "shell": true}. Use shell only for
  // Windows .cmd shims such as npm (Node refuses to spawn .cmd files without a shell).
  for (const entry of cfg.commands) {
    const raw = Array.isArray(entry) ? entry : entry.cmd;
    const useShell = !Array.isArray(entry) && entry.shell === true;
    const argv = raw.map((a) => (a === '{py}' ? py : a));
    const r = spawnSync(argv[0], argv.slice(1), {
      cwd: root, encoding: 'utf8', shell: useShell,
      timeout: (cfg.perCommandTimeoutSec || 300) * 1000, stdio: ['ignore', 'pipe', 'pipe'],
    });
    const out = `${r.stdout || ''}${r.stderr || ''}`;
    log += `\n$ ${raw.join(' ')}\n${out}`;
    if (r.status !== 0) failures.push(`${raw.join(' ')} (exit ${r.status ?? r.signal ?? r.error?.code})`);
  }

  if (!failures.length) { try { fs.unlinkSync(triesFile); } catch {} process.exit(0); }

  fs.appendFileSync(triesFile, 'try\n');
  const tries = fs.readFileSync(triesFile, 'utf8').split('\n').filter(Boolean).length;
  if (tries > MAX_TRIES) {
    try { fs.unlinkSync(triesFile); } catch {}
    console.log(JSON.stringify({ systemMessage: `Repo checks still failing after ${MAX_TRIES} tries: ${failures.join('; ')}` }));
    process.exit(0);
  }
  const tail = log.split('\n').slice(-TAIL_LINES).join('\n').slice(-TAIL_CHARS);
  process.stderr.write(`Repo checks failed:\n${failures.map((f) => `- ${f}`).join('\n')}\n${tail}\n`);
  process.stderr.write("If a check is wrong or you can't reach something, don't work around it. Say what's blocking you.\n");
  console.log('Checks failed');
  process.exit(2);
}

main();
