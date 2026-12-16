// Tests for the Otto integration: controller eligibility and the single-writer rule.
//
// The strict addressed-mailbox rules are Otto's own grammar and are proved through Otto's real code by the
// Astrid Dev → Otto → OMP suite (`tests/astrid-otto`, `tests/omp-e2e/otto.test.mjs`), not here.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseOmpVersion, controllerEligibility, assertControllerEligible, singleWriterGuard } from './index.mjs'
import { spawnSync } from 'node:child_process'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const CHECK = path.join(path.dirname(fileURLToPath(import.meta.url)), 'check.mjs')

test('parseOmpVersion normalizes version strings', () => {
  assert.equal(parseOmpVersion('19.6.1'), '19.6.1')
  assert.equal(parseOmpVersion('omp 17.4.0'), '17.4.0')
  assert.equal(parseOmpVersion('v17.4.0+canary'), '17.4.0')
  assert.equal(parseOmpVersion('no version here'), null)
})

test('the controller is eligible only on 17.4.0 and only for a non-interactive file', () => {
  assert.equal(controllerEligibility({ controllerVersion: '0.5.0', ompVersion: '17.4.0' }).ok, true)
  assert.equal(controllerEligibility({ controllerVersion: '0.5.0', ompVersion: '19.6.1' }).ok, false)
  const interactive = controllerEligibility({ controllerVersion: '0.5.0', ompVersion: '17.4.0', interactive: true })
  assert.equal(interactive.ok, false)
  assert.match(interactive.reason, /never own an interactive/)
  assert.equal(controllerEligibility({ controllerVersion: '9.9.9', ompVersion: '17.4.0' }).ok, false)
  assert.equal(controllerEligibility({ controllerVersion: '0.5.0' }).ok, false)
  assert.throws(() => assertControllerEligible({ controllerVersion: '0.5.0', ompVersion: '19.6.1' }), /supports OMP 17\.4\.0/)
})

test('never a second writer on a branch a live session may push', () => {
  const writers = [{ branch: 'task/87/1', sessionId: 'sessA', live: true }]
  assert.equal(singleWriterGuard({ branch: 'task/87/1', sessionId: 'sessB', writers }).ok, false)
  assert.equal(singleWriterGuard({ branch: 'task/87/1', sessionId: 'sessA', writers }).ok, true) // same session
  assert.equal(singleWriterGuard({ branch: 'task/87/2', sessionId: 'sessB', writers }).ok, true) // other branch
  assert.equal(singleWriterGuard({ branch: 'task/87/1', sessionId: 'sessB', writers: [{ branch: 'task/87/1', sessionId: 'sessA', live: false }] }).ok, true)
})

test('the check.mjs preflight refuses the wrong OMP and a second writer', () => {
  const ok = spawnSync('node', [CHECK, '--omp', '17.4.0', '--controller', '0.5.0'], { encoding: 'utf8' })
  assert.equal(ok.status, 0, ok.stderr)
  assert.match(ok.stdout, /ok:/)
  const wrong = spawnSync('node', [CHECK, '--omp', '19.6.1', '--controller', '0.5.0'], { encoding: 'utf8' })
  assert.equal(wrong.status, 1)
  assert.match(wrong.stderr, /supports OMP 17\.4\.0/)
  const inter = spawnSync('node', [CHECK, '--omp', '17.4.0', '--interactive'], { encoding: 'utf8' })
  assert.equal(inter.status, 1)
  const writer = spawnSync('node', [CHECK, '--branch', 'task/87/1', '--session', 'sessB', '--writer', 'task/87/1:sessA:live'], { encoding: 'utf8' })
  assert.equal(writer.status, 1)
  assert.match(writer.stderr, /live writer/)
})
