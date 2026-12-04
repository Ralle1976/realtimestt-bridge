#!/usr/bin/env node

const { execFileSync, spawn } = require("node:child_process");
const { join } = require("node:path");
const { existsSync, unlinkSync } = require("node:fs");
const {
  atomicWriteFile,
  finish,
  isProcessRunning,
  isSymlink,
  pythonSpawn,
  readPidFile,
  readStdinJson,
  resolvePythonCommand,
  validateLanguage
} = require("../lib/stt-runtime.cjs");

// Time the daemon gets to fail, e.g. when RealtimeSTT is not installed
const STARTUP_GRACE_MS = 1500;

/**
 * Ask the daemon which package it needs before starting it.
 *
 * Without this the daemon failed silently in the background and the caller
 * answered "see stt_daemon.log"; the user never learned that RealtimeSTT is
 * the missing piece. The check exits 1 when a package is missing, so its
 * JSON has to be read from the error as well.
 */
function checkDaemonPackages(pythonCmd, pluginRoot) {
  const { command, args, options } = pythonSpawn(pythonCmd, ["stt_daemon.py", "--check"]);
  let stdout;
  try {
    stdout = execFileSync(command, args, {
      ...options,
      cwd: pluginRoot,
      timeout: 15000,
      encoding: "utf8"
    });
  } catch (err) {
    if (!err.stdout) {
      // The interpreter itself could not run: the spawn below reports that
      // with its own, more precise error. Only an explicit "not ready"
      // answer blocks the start.
      return { ready: true };
    }
    stdout = err.stdout;
  }
  try {
    const result = JSON.parse(stdout);
    return result && result.ready === false ? result : { ready: true };
  } catch {
    return { ready: true };
  }
}

async function main() {
  const input = await readStdinJson({ strict: true });
  if (!input.ok) {
    process.stdout.write(JSON.stringify({
      success: false,
      error_type: input.error,
      message: input.message
    }, null, 2));
    process.exit(1);
  }
  const payload = input.data;

  const langCheck = validateLanguage(payload.language);
  if (!langCheck.ok) {
    process.stdout.write(JSON.stringify({
      success: false,
      error_type: "invalid_input",
      message: langCheck.message
    }, null, 2));
    process.exit(1);
  }

  let triggerPrefix = "claude schreibe";
  if (payload.trigger_prefix !== undefined && payload.trigger_prefix !== null) {
    if (typeof payload.trigger_prefix !== "string" || !payload.trigger_prefix.trim()) {
      process.stdout.write(JSON.stringify({
        success: false,
        error_type: "invalid_input",
        message: "Invalid 'trigger_prefix': expected a non-empty string."
      }, null, 2));
      process.exit(1);
    }
    triggerPrefix = payload.trigger_prefix.trim().toLowerCase();
  }

  const pluginRoot = join(__dirname, "..");
  const pidFile = (process.env.STT_ARM_PID_FILE || "").trim() || join(pluginRoot, "stt_daemon.pid");

  if (existsSync(pidFile)) {
    const existingPid = readPidFile(pidFile);
    if (existingPid !== null && isProcessRunning(existingPid)) {
      finish({
        success: false,
        error: "already_armed",
        message: "STT daemon already armed (pid file exists). Use /stt-disarm first if stuck.",
        pid: existingPid
      });
      return;
    }
    // Stale or corrupt PID file: the daemon is gone, so the leftover is removed
    if (!isSymlink(pidFile)) {
      try {
        unlinkSync(pidFile);
      } catch {
        // Ignore race
      }
    }
  }

  const env = {
    ...process.env,
    STT_LANGUAGE: langCheck.value,
    STT_TRIGGER_PREFIX: triggerPrefix,
    STT_STOP_WORD: "claude stop"
  };

  const pythonCmd = resolvePythonCommand();

  const check = checkDaemonPackages(pythonCmd, pluginRoot);
  if (!check.ready) {
    finish({
      success: false,
      error: "missing_dependencies",
      error_type: "missing_dependencies",
      message: check.message || "The STT daemon cannot start; a package is missing.",
      missing: check.missing || []
    });
    return;
  }

  const {
    command: spawnCommand,
    args: spawnArgs,
    options: spawnOptions
  } = pythonSpawn(pythonCmd, ["stt_daemon.py"]);
  // spawn, not execFile: with execFile this process stayed alive for as long
  // as the daemon ran, and the command never returned.
  const child = spawn(
    spawnCommand,
    spawnArgs,
    {
      ...spawnOptions,
      cwd: pluginRoot,
      env,
      detached: true,
      stdio: "ignore"
    }
  );

  // A daemon that dies at once must not be stored as armed; its PID file
  // would block every later start. It gets a grace period to fail.
  let timer;
  const outcome = await new Promise((resolve) => {
    child.once("spawn", () => {
      timer = setTimeout(() => resolve({ ok: true }), STARTUP_GRACE_MS);
    });
    child.once("exit", (code, signal) =>
      resolve({
        ok: false,
        reason: code === null ? `signal ${signal}` : `exit code ${code}`
      })
    );
    child.once("error", (err) =>
      resolve({ ok: false, reason: err.message, spawnFailed: true })
    );
  });
  clearTimeout(timer);
  child.unref();

  if (!outcome.ok) {
    const resp = outcome.spawnFailed
      ? {
          success: false,
          error: "spawn_failed",
          error_type: "spawn_failed",
          message: `Failed to start STT daemon with '${pythonCmd}': ${outcome.reason}`
        }
      : {
          success: false,
          error: "daemon_start_failed",
          error_type: "daemon_start_failed",
          message: `STT daemon could not start (${outcome.reason}), see stt_daemon.log in the plugin directory.`
        };
    process.stdout.write(JSON.stringify(resp, null, 2));
    process.exit(1);
  }

  atomicWriteFile(pidFile, String(child.pid));

  finish({
    success: true,
    message: "RealtimeSTT daemon armed.",
    pid: child.pid,
    trigger_prefix: env.STT_TRIGGER_PREFIX
  });
}

main().catch((err) => {
  console.error("Unexpected error in stt-arm command:", err);
  process.exit(1);
});
