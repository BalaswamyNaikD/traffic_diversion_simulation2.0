import express from 'express';
import http from 'http';
import fs from 'fs';
import os from 'os';
import path from 'path';
import { spawn, spawnSync, type ChildProcess } from 'child_process';
import { createServer as createViteServer } from 'vite';

const PORT = Number(process.env.PORT || 3000);
const FASTAPI_HOST = '127.0.0.1';
const FASTAPI_PORT = Number(process.env.FASTAPI_PORT || 8001);
const IS_PROD = process.env.NODE_ENV === 'production';

let pythonProcess: ChildProcess | null = null;
let isShuttingDown = false;
let isBootstrapping = false;
let bootstrapPromise: Promise<boolean> | null = null;
let bootstrapError: string | null = null;
let restartTimer: NodeJS.Timeout | null = null;
let consecutiveFailures = 0;

function getVenvPythonPath(): string {
  return path.resolve(process.cwd(), 'backend', '.venv', 'bin', 'python');
}

function getUvPath(): string | null {
  const candidates = [
    path.join(os.homedir(), '.local', 'bin', 'uv'),
    '/root/.local/bin/uv',
    '/usr/local/bin/uv',
  ];
  for (const p of candidates) {
    if (fs.existsSync(p)) {
      return p;
    }
  }
  const probe = spawnSync('which', ['uv'], { encoding: 'utf8' });
  if (probe.status === 0 && probe.stdout.trim()) {
    return probe.stdout.trim();
  }
  return null;
}

function hasWorkingPythonEnv(pythonExec: string): boolean {
  if (!fs.existsSync(pythonExec) && pythonExec !== 'python3') {
    return false;
  }
  const probe = spawnSync(
    pythonExec,
    [
      '-c',
      "import importlib.util, sys; mods = ['uvicorn', 'fastapi', 'uxsim', 'cv2', 'ultralytics', 'reportlab']; sys.exit(0 if all(importlib.util.find_spec(m) is not None for m in mods) else 1)",
    ],
    { cwd: process.cwd(), stdio: 'ignore', timeout: 10000 }
  );
  return probe.status === 0;
}

function runCommandAsync(
  command: string,
  args: string[],
  envExtra?: Record<string, string>
): Promise<boolean> {
  return new Promise((resolve) => {
    const child = spawn(command, args, {
      cwd: process.cwd(),
      stdio: 'inherit',
      env: { ...process.env, ...envExtra },
    });
    child.on('error', (err) => {
      console.error(`[bootstrap] failed to run ${command}:`, err.message);
      resolve(false);
    });
    child.on('exit', (code) => {
      resolve(code === 0);
    });
  });
}

async function ensurePythonEnvironment(): Promise<string | null> {
  const venvPython = getVenvPythonPath();
  if (hasWorkingPythonEnv(venvPython)) {
    bootstrapError = null;
    return venvPython;
  }
  if (hasWorkingPythonEnv('python3')) {
    bootstrapError = null;
    return 'python3';
  }

  if (bootstrapPromise) {
    const ok = await bootstrapPromise;
    return ok ? venvPython : null;
  }

  isBootstrapping = true;
  bootstrapError = null;
  console.log('[backend] Python virtualenv missing or incomplete — auto-bootstrapping backend/.venv...');

  bootstrapPromise = (async () => {
    try {
      let uvBin = getUvPath();
      if (!uvBin) {
        console.log('[backend] Installing uv package manager...');
        const installed = await runCommandAsync('sh', [
          '-c',
          'curl -LsSf https://astral.sh/uv/install.sh | sh',
        ]);
        if (!installed) {
          bootstrapError = 'Failed to install uv package manager.';
          return false;
        }
        uvBin = getUvPath();
      }
      if (!uvBin) {
        bootstrapError = 'uv binary not found after installation.';
        return false;
      }

      const venvDir = path.resolve(process.cwd(), 'backend', '.venv');
      if (!fs.existsSync(venvPython)) {
        const created = await runCommandAsync(uvBin, ['venv', venvDir, '--python', '3.11']);
        if (!created) {
          bootstrapError = 'Failed to create Python 3.11 virtual environment.';
          return false;
        }
      }

      const torchOk = await runCommandAsync(uvBin, [
        'pip',
        'install',
        '--python',
        venvPython,
        '--index-url',
        'https://download.pytorch.org/whl/cpu',
        'torch',
        'torchvision',
      ]);
      if (!torchOk) {
        bootstrapError = 'Failed to install PyTorch CPU runtime.';
        return false;
      }

      const reqOk = await runCommandAsync(uvBin, [
        'pip',
        'install',
        '--python',
        venvPython,
        '-r',
        path.resolve(process.cwd(), 'requirements.txt'),
      ]);
      if (!reqOk) {
        bootstrapError = 'Failed to install Python backend dependencies from requirements.txt.';
        return false;
      }

      const verified = hasWorkingPythonEnv(venvPython);
      if (!verified) {
        bootstrapError = 'Python dependencies installed but verification import failed.';
        return false;
      }
      console.log('[backend] Python virtualenv bootstrap complete.');
      return true;
    } catch (err) {
      bootstrapError = err instanceof Error ? err.message : String(err);
      return false;
    } finally {
      isBootstrapping = false;
      bootstrapPromise = null;
    }
  })();

  const ok = await bootstrapPromise;
  return ok ? venvPython : null;
}

function checkBackendAlive(): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(
      { host: FASTAPI_HOST, port: FASTAPI_PORT, path: '/api/health', timeout: 1000 },
      (res) => {
        res.resume();
        resolve(res.statusCode === 200);
      }
    );
    req.on('error', () => resolve(false));
    req.on('timeout', () => {
      req.destroy();
      resolve(false);
    });
  });
}

function scheduleRestart(): void {
  if (isShuttingDown || restartTimer) return;
  if (consecutiveFailures >= 8) {
    console.error('[fastapi] Stopped auto-restart after repeated failures.');
    return;
  }
  const delayMs = Math.min(15000, 1500 * Math.pow(1.5, consecutiveFailures));
  restartTimer = setTimeout(() => {
    restartTimer = null;
    void ensureFastApiRunning();
  }, delayMs);
}

async function ensureFastApiRunning(): Promise<void> {
  if (isShuttingDown) return;
  if (await checkBackendAlive()) {
    consecutiveFailures = 0;
    return;
  }
  if (pythonProcess && !pythonProcess.killed) {
    return;
  }

  const pythonExec = await ensurePythonEnvironment();
  if (!pythonExec) {
    consecutiveFailures += 1;
    console.error('[fastapi] Unable to prepare Python environment:', bootstrapError);
    scheduleRestart();
    return;
  }

  console.log(`[fastapi] Starting uvicorn with ${pythonExec}...`);
  pythonProcess = spawn(
    pythonExec,
    ['-m', 'uvicorn', 'backend.main:app', '--host', FASTAPI_HOST, '--port', String(FASTAPI_PORT)],
    {
      cwd: process.cwd(),
      stdio: 'inherit',
    }
  );

  pythonProcess.on('error', (err) => {
    console.error('[fastapi] spawn error:', err.message);
    pythonProcess = null;
    consecutiveFailures += 1;
    scheduleRestart();
  });

  pythonProcess.on('exit', (code) => {
    pythonProcess = null;
    if (!isShuttingDown) {
      if (code !== null && code !== 0) {
        console.error(`[fastapi] exited unexpectedly with code ${code}; scheduling restart...`);
      }
      consecutiveFailures += 1;
      scheduleRestart();
    }
  });

  // Wait up to 15s for Uvicorn to start accepting connections
  for (let i = 0; i < 60; i++) {
    if (isShuttingDown || !pythonProcess) return;
    if (await checkBackendAlive()) {
      consecutiveFailures = 0;
      console.log('[fastapi] Backend healthy and accepting requests.');
      return;
    }
    await new Promise((r) => setTimeout(r, 250));
  }
}

function proxyToFastApi(req: express.Request, res: express.Response): void {
  const options: http.RequestOptions = {
    hostname: FASTAPI_HOST,
    port: FASTAPI_PORT,
    path: req.originalUrl,
    method: req.method,
    timeout: 180000,
    headers: {
      ...req.headers,
      host: `${FASTAPI_HOST}:${FASTAPI_PORT}`,
    },
  };

  const proxyReq = http.request(options, (proxyRes) => {
    res.status(proxyRes.statusCode || 502);
    for (const [key, value] of Object.entries(proxyRes.headers)) {
      if (value !== undefined) {
        res.setHeader(key, value);
      }
    }
    proxyRes.pipe(res);
  });

  proxyReq.on('error', (err) => {
    if (!isShuttingDown && !pythonProcess && !isBootstrapping) {
      void ensureFastApiRunning();
    }
    if (!res.headersSent) {
      res.status(503).json({
        status: isBootstrapping ? 'bootstrapping' : 'starting',
        detail: isBootstrapping
          ? 'Installing Python traffic simulation & YOLO dependencies — backend will be ready in ~15 seconds.'
          : bootstrapError || 'FastAPI backend is starting up. Retrying automatically...',
        error: err.message,
      });
    }
  });

  req.pipe(proxyReq);
}

async function startServer(): Promise<void> {
  // Kick off FastAPI startup/bootstrap immediately without blocking port 3000 binding
  const fastApiInit = ensureFastApiRunning();
  // If venv is already present, wait up to 5s so initial requests hit a warm backend right away
  if (fs.existsSync(getVenvPythonPath())) {
    await Promise.race([fastApiInit, new Promise((r) => setTimeout(r, 5000))]);
  }

  const app = express();

  app.use('/api', (req, res) => {
    proxyToFastApi(req, res);
  });

  if (!IS_PROD) {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(process.cwd(), 'dist');
    app.use(express.static(distDir));
    app.get('/{*splat}', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  const server = app.listen(PORT, '0.0.0.0', () => {
    console.log(`Godavari Traffic Twin server listening on http://0.0.0.0:${PORT}`);
  });

  const shutdown = () => {
    isShuttingDown = true;
    if (restartTimer) {
      clearTimeout(restartTimer);
      restartTimer = null;
    }
    if (pythonProcess) {
      pythonProcess.kill('SIGTERM');
    }
    server.close(() => process.exit(0));
  };

  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
}

startServer().catch((err) => {
  console.error('Failed to start server:', err);
  process.exit(1);
});
