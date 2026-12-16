#!/usr/bin/env node
// Executable launcher for the otto board transport.
//
//   node adapters/omp/otto/launch.mjs run <config.json>
//   node adapters/omp/otto/launch.mjs emit <assignment.json>   # print a config
//   node adapters/omp/otto/launch.mjs check <config.json>      # validate only
//
// `run` starts startOtto with a minimal local host whose onEvent durably
// appends each wake to <stateDir>/otto/events.jsonl before it resolves. It is
// a standalone smoke harness, not the OMP extension: the real extension wires
// startOtto into a session (see README.md).
import fs from 'node:fs'
import path from 'node:path'
import { startOtto, validateOtto, configFromAssignment } from './index.mjs'

function readJson(file) {
  return JSON.parse(fs.readFileSync(file, 'utf8'))
}

function stateDirFor(config) {
  return process.env.OMP_ISSUE_HOME ? path.resolve(process.env.OMP_ISSUE_HOME) : path.resolve('.', 'otto-state')
}

function appendDurable(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 })
  const fd = fs.openSync(file, 'a', 0o600)
  try {
    fs.writeSync(fd, JSON.stringify(value) + '\n')
    fs.fsyncSync(fd)
  } finally {
    fs.closeSync(fd)
  }
}

async function main(argv) {
  const [command, file] = argv
  if (!command || !file) {
    console.error('usage: launch.mjs <run|emit|check> <file.json>')
    return 2
  }
  if (command === 'emit') {
    process.stdout.write(JSON.stringify(configFromAssignment(readJson(file)), null, 2) + '\n')
    return 0
  }
  if (command === 'check') {
    validateOtto(readJson(file))
    process.stdout.write('ok\n')
    return 0
  }
  if (command !== 'run') {
    console.error(`unknown command ${command}`)
    return 2
  }

  const config = validateOtto(readJson(file))
  const stateDir = stateDirFor(config)
  const events = path.join(stateDir, 'otto', 'events.jsonl')
  const handle = await startOtto({
    config,
    sessionId: config.sessionId,
    stateDir,
    onEvent: async (event) => {
      appendDurable(events, { ...event, receivedAt: new Date().toISOString() })
      process.stdout.write(`wake ${event.id} ${event.issue} ${event.actor} ${event.url}\n`)
    },
    onError: (error) => process.stderr.write(`error: ${error.message}\n`),
  })
  process.stdout.write(`otto transport ready for ${config.repository}#${config.rootIssue} run ${config.run}\n`)
  const shutdown = async () => { await handle.close(); process.exit(0) }
  process.on('SIGINT', shutdown)
  process.on('SIGTERM', shutdown)
  return new Promise(() => {})
}

main(process.argv.slice(2))
  .then((code) => { if (typeof code === 'number') process.exit(code) })
  .catch((error) => { console.error(error.message); process.exit(1) })
