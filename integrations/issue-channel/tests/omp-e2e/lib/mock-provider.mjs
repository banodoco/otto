// Loopback, deterministic OpenAI-compatible provider for the OMP acceptance
// harness. Speaks just enough of `POST /v1/chat/completions` (SSE streaming),
// which is what OMP's `openai-completions` api drives.
//
// It never reaches the network beyond 127.0.0.1 and holds no credentials. Every
// received request is recorded so tests can count "native model turns".
//
// Usage:
//   const provider = await startMockProvider()
//   provider.url                  // http://127.0.0.1:<port>/v1
//   provider.requests             // array of { body, headers, at }
//   provider.setReply(fn)         // (body, index) => { text?, toolCalls?, finishReason?, error? }
//   provider.setMode("ok" | "http-error" | "hang")
//   await provider.close()

import http from 'node:http'

function sseChunk(obj) {
  return `data: ${JSON.stringify(obj)}\n\n`
}

function baseChunk(id, model, delta, finishReason = null) {
  return {
    id,
    object: 'chat.completion.chunk',
    created: Math.floor(Date.now() / 1000),
    model,
    choices: [{ index: 0, delta, finish_reason: finishReason }],
  }
}

export async function startMockProvider(options = {}) {
  const requests = []
  let replyFn = options.reply ?? (() => ({ text: 'ack' }))
  let mode = options.mode ?? 'ok'

  const server = http.createServer((req, res) => {
    const chunks = []
    req.on('data', c => chunks.push(c))
    req.on('end', () => {
      const raw = Buffer.concat(chunks).toString('utf8')
      let body = null
      try {
        body = raw ? JSON.parse(raw) : null
      } catch {}
      const record = { method: req.method, url: req.url, headers: req.headers, body, at: Date.now() }
      if (req.method === 'POST' && req.url?.includes('/chat/completions')) {
        requests.push(record)
        handleCompletions(req, res, body, record)
      } else if (req.method === 'GET' && req.url?.includes('/models')) {
        res.writeHead(200, { 'content-type': 'application/json' })
        res.end(JSON.stringify({ object: 'list', data: [{ id: 'e2e-deterministic', object: 'model' }] }))
      } else {
        res.writeHead(404, { 'content-type': 'application/json' })
        res.end(JSON.stringify({ error: { message: 'not found', type: 'invalid_request_error' } }))
      }
    })
  })

  function handleCompletions(req, res, body, record) {
    if (mode === 'http-error') {
      res.writeHead(500, { 'content-type': 'application/json' })
      res.end(JSON.stringify({ error: { message: 'mock provider failure', type: 'server_error' } }))
      return
    }
    if (mode === 'hang') {
      res.writeHead(200, { 'content-type': 'text/event-stream' })
      res.write(': keepalive\n\n')
      return // never closes
    }

    const index = requests.length - 1
    let reply
    try {
      reply = replyFn(body, index) ?? {}
    } catch (error) {
      reply = { error: String(error?.message ?? error) }
    }
    if (reply.error) {
      res.writeHead(500, { 'content-type': 'application/json' })
      res.end(JSON.stringify({ error: { message: reply.error, type: 'server_error' } }))
      return
    }

    const model = body?.model ?? 'e2e-deterministic'
    const id = `chatcmpl-${index}`
    res.writeHead(200, {
      'content-type': 'text/event-stream',
      'cache-control': 'no-cache',
      connection: 'keep-alive',
    })

    const emit = () => {
      const write = obj => res.write(sseChunk(obj))
      write(baseChunk(id, model, { role: 'assistant' }))
      if (reply.reasoning) write(baseChunk(id, model, { reasoning: reply.reasoning }))
      const text = reply.text ?? ''
      if (text) write(baseChunk(id, model, { content: text }))
      if (Array.isArray(reply.toolCalls) && reply.toolCalls.length) {
        write(
          baseChunk(id, model, {
            tool_calls: reply.toolCalls.map((tc, i) => ({
              index: i,
              id: tc.id ?? `call_${index}_${i}`,
              type: 'function',
              function: { name: tc.name, arguments: JSON.stringify(tc.arguments ?? {}) },
            })),
          }),
        )
      }
      write(baseChunk(id, model, {}, reply.finishReason ?? 'stop'))
      res.write('data: [DONE]\n\n')
      res.end()
    }

    // Keep the response (and thus the turn) open for a while; used by the
    // "busy" acceptance case to force overlapping deliveries.
    if (reply.delayMs > 0) setTimeout(emit, reply.delayMs)
    else emit()
  }

  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve))
  const port = server.address().port

  return {
    url: `http://127.0.0.1:${port}/v1`,
    port,
    requests,
    setReply(fn) {
      replyFn = fn
    },
    setMode(next) {
      mode = next
    },
    reset() {
      requests.length = 0
      mode = 'ok'
    },
    close() {
      return new Promise(resolve => server.close(() => resolve()))
    },
  }
}
