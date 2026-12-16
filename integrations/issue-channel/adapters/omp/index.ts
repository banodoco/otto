// OMP issue-channel extension entry point.
//
// Load explicitly with a portable absolute path:
//   omp -e /absolute/path/adapters/omp/index.ts
//
// The extension has no runtime dependencies: all behavior lives in plain ESM
// modules under ./src and uses only the Node standard library. This file only
// imports OMP types (erased at load) and the local implementation.
import type { ExtensionAPI } from '@oh-my-pi/pi-coding-agent';
import { createIssueChannel } from './src/channel.mjs';

export default function issueChannel(pi: ExtensionAPI): void {
  createIssueChannel(pi);
}
