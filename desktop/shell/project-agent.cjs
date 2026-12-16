// The renderer can start, inspect or stop a local task. Only main can relay
// the engine-authored planner request to the fixed managed endpoint.
function projectAgent({ backendUrl, launchToken, vault, managedOrigin, origin }) {
  const prefix = '/api/desktop/project-agent';
  const publicRoute = /^\/api\/desktop\/project-agent\/([1-9]\d*)(?:\/(consent|runs)(?:\/([0-9a-f-]{36})\/(stop|preview))?)?$/;
  const running = new Map();
  const methods = {
    state: ['GET'], consent: ['PUT', 'DELETE'], runs: ['POST'], stop: ['POST'], preview: ['GET'],
  };
  const problem = (status, detail) => Response.json({ detail }, { status, headers: { 'Cache-Control': 'no-store' } });

  function local(route, method = 'GET', body, signal) {
    const headers = { Origin: origin, 'X-Struvo-Launch-Token': launchToken, 'Content-Type': 'application/json' };
    if (route.startsWith(`${prefix}/internal/`)) headers['X-Struvo-Agent-Token'] = launchToken;
    return fetch(new URL(route, backendUrl), {
      method, headers,
      body, signal, redirect: 'error',
    });
  }

  async function bounded(response, limit) {
    const reader = response.body?.getReader();
    if (!reader) throw new Error('Missing response body.');
    const parts = [];
    let size = 0;
    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) return Buffer.concat(parts).toString('utf8');
        size += value.byteLength;
        if (size > limit) throw new Error('Request or response exceeded its limit.');
        parts.push(value);
      }
    } finally {
      await reader.cancel().catch(() => {});
    }
  }

  async function run(projectId, taskId, controller) {
    const internal = `${prefix}/internal/${projectId}/${taskId}`;
    const { signal } = controller;
    let failure = 'offline';
    try {
      const bearer = await vault.read();
      if (!bearer) {
        failure = 'credential';
        return;
      }
      const input = await local(`${internal}/request`, 'GET', undefined, signal);
      if (!input.ok) {
        failure = 'rejected';
        return;
      }
      const body = await bounded(input, 24_000);
      signal.throwIfAborted();
      const cloud = await fetch(new URL('/api/assistant/project-plan', managedOrigin), {
        method: 'POST', redirect: 'error',
        headers: { Authorization: `Bearer ${bearer}`, 'Content-Type': 'application/json' },
        body, signal: AbortSignal.any([signal, AbortSignal.timeout(165_000)]),
      });
      failure = 'rejected';
      if (!cloud.ok) {
        await cloud.body?.cancel();
        if (cloud.status === 401 || cloud.status === 403) failure = 'credential';
        return;
      }
      const plan = await bounded(cloud, 24_000);
      signal.throwIfAborted();
      let next = await local(`${internal}/plan`, 'POST', plan, signal);
      while (next.ok && (await next.json()).continue) {
        signal.throwIfAborted();
        next = await local(`${internal}/advance`, 'POST', undefined, signal);
      }
      if (next.ok) failure = null;
    } catch {
      // The local engine records an actionable failure without saving remote text.
    } finally {
      if (failure && !signal.aborted) {
        await local(`${internal}/fail`, 'POST', JSON.stringify({ kind: failure })).catch(() => {});
      }
      running.delete(taskId);
    }
  }

  async function handle(request, route) {
    const match = publicRoute.exec(route);
    if (!match || new URL(request.url).search) return problem(404, 'Route not found.');
    const [, projectId, section, taskId, action] = match;
    if ((taskId && section !== 'runs') || !methods[action || section || 'state'].includes(request.method)) {
      return problem(405, 'Unsupported project agent request.');
    }
    if (section === 'runs' && !taskId) {
      if (!await vault.read()) return problem(503, 'Set a managed AI access token in Settings to run a project task.');
      const response = await local(route, request.method, await bounded(request, 20_000));
      if (response.ok) {
        const task = await response.clone().json();
        const controller = new AbortController();
        running.set(task.id, { projectId, controller });
        void run(projectId, task.id, controller);
      }
      return response;
    }
    if (section === 'consent' && request.method === 'DELETE') {
      for (const task of running.values()) {
        if (task.projectId === projectId) task.controller.abort();
      }
    } else if (action === 'stop') {
      const task = running.get(taskId);
      if (task?.projectId === projectId) task.controller.abort();
    }
    return local(route, request.method);
  }

  return {
    handle,
    shutdown() {
      for (const task of running.values()) task.controller.abort();
    },
  };
}

module.exports = { projectAgent };
