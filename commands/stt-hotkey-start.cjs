#!/usr/bin/env node

/**
 * stt-hotkey-start.cjs - Startet den STT Hotkey-Daemon
 *
 * Der Daemon laeuft KOMPLETT UNABHAENGIG von Claude Code.
 * Auch wenn Claude Code busy ist, funktionieren die Steuerungen
 * ueber das private benutzerspezifische Runtime-Verzeichnis.
 */

const { spawn } = require("node:child_process");
const path = require("node:path");
const {
  finish,
  getRuntimePaths,
  isProcessRunning,
  pythonSpawn,
  readPidFile,
  readStdinJson,
  resolvePythonCommand,
  safeReadTextFile,
  validateLanguage,
  validateModelName
} = require("../lib/stt-runtime.cjs");

const SCRIPT_DIR = path.dirname(__dirname);
const DAEMON_SCRIPT = path.join(SCRIPT_DIR, "stt_hotkey_daemon.py");

function isDaemonRunning(pidFile) {
  const pid = readPidFile(pidFile);
  if (pid !== null && isProcessRunning(pid)) {
    return pid;
  }
  return null;
}

function getStatus(statusFile) {
  const raw = safeReadTextFile(statusFile);
  if (raw) {
    try {
      return JSON.parse(raw);
    } catch {
      // Fall through to default
    }
  }
  return { status: "not_running" };
}

/**
 * The daemon's own answer to "can I record?".
 *
 * A daemon that runs but cannot record (missing package, model not
 * downloaded) used to be reported as a plain success by this wrapper: the
 * reason was only in the status file, and only /stt-hotkey-status read it.
 */
function readDaemonStatus(statusFile, pid) {
  const status = getStatus(statusFile);
  if (status.pid !== pid) {
    return { status: "starting" };
  }
  return status;
}

function statusFields(status) {
  const fields = {
    status: status.status || "starting",
    ready: status.status === "ready"
  };
  if (status.message) {
    fields.status_message = status.message;
  }
  if (status.model) {
    fields.model = status.model;
  }
  return fields;
}

function buildControls(paths, pid) {
  const controls = {
    start_recording: paths.startTrigger,
    stop_recording: paths.stopTrigger,
    hotkey: "F9 (falls evdev installiert)",
    stop_daemon: "/stt-hotkey-stop"
  };
  if (process.platform !== "win32" && pid) {
    controls.toggle = `kill -SIGUSR1 ${pid}`;
  }
  return controls;
}

async function main() {
  const paths = getRuntimePaths();
  const payload = await readStdinJson();

  // No default here: without a model in the payload or the environment the
  // daemon uses the model selected with /stt-models.
  const modelCheck = validateModelName(payload.model, (process.env.STT_MODEL || "").trim() || null);
  if (!modelCheck.ok) {
    finish({
      success: false,
      error: "invalid_input",
      message: modelCheck.message
    });
    return;
  }

  const langCheck = validateLanguage(payload.language !== undefined ? payload.language : (process.env.STT_LANGUAGE || "de"));
  if (!langCheck.ok) {
    finish({
      success: false,
      error: "invalid_input",
      message: langCheck.message
    });
    return;
  }

  // Check if already running
  const existingPid = isDaemonRunning(paths.pidFile);
  if (existingPid) {
    const status = readDaemonStatus(paths.statusFile, existingPid);
    finish({
      success: true,
      message: "STT Hotkey Daemon laeuft bereits",
      already_running: true,
      pid: existingPid,
      ...statusFields(status),
      runtime_dir: paths.runtimeDir,
      transcript_file: paths.transcriptFile,
      controls: buildControls(paths, existingPid)
    });
    return;
  }

  const pythonCmd = resolvePythonCommand();
  const {
    command: spawnCommand,
    args: spawnArgs,
    options: spawnOptions
  } = pythonSpawn(pythonCmd, [DAEMON_SCRIPT, "start"]);
  const daemonEnv = {
    ...process.env,
    STT_RUNTIME_DIR: paths.runtimeDir,
    STT_LANGUAGE: langCheck.value || "de"
  };
  // STT_MODEL stays unset when the caller named none: the daemon then uses
  // the model selected with /stt-models.
  if (modelCheck.value !== null) {
    daemonEnv.STT_MODEL = modelCheck.value;
  }

  const child = spawn(spawnCommand, spawnArgs, {
    ...spawnOptions,
    stdio: ["ignore", "pipe", "pipe"],
    // A detached process on Windows does not write into the pipes of its
    // parent, so the error of the daemon would be lost.
    detached: process.platform !== "win32",
    env: daemonEnv
  });

  let stdout = "";
  let stderr = "";

  child.stdout.on("data", (data) => {
    stdout += data.toString();
  });

  child.stderr.on("data", (data) => {
    stderr += data.toString();
  });

  let timer;
  await new Promise((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      resolve();
    };
    // Timeout after 3 seconds
    timer = setTimeout(finish, 3000);
    child.once("close", finish);
    child.once("error", (err) => {
      stderr += err.message;
      finish();
    });
  });
  clearTimeout(timer);

  // The forked daemon inherits both pipes and keeps them open for as long as
  // it runs. Closing them here lets this process exit; unref() alone does not.
  child.stdout.destroy();
  child.stderr.destroy();
  child.unref();

  // Check if started successfully
  await new Promise((r) => setTimeout(r, 500));
  const pid = isDaemonRunning(paths.pidFile);

  if (pid) {
    const status = readDaemonStatus(paths.statusFile, pid);
    finish({
      success: true,
      message: "STT Hotkey Daemon gestartet",
      pid: pid,
      ...statusFields(status),
      model: status.model || modelCheck.value,
      language: langCheck.value || "de",
      runtime_dir: paths.runtimeDir,
      controls: buildControls(paths, pid),
      transcript_file: paths.transcriptFile
    });
  } else {
    finish({
      success: false,
      error: "daemon_start_failed",
      message: "Daemon konnte nicht gestartet werden",
      stdout: stdout.trim(),
      stderr: stderr.trim()
    });
  }
}

main().catch((err) => {
  finish({
    success: false,
    error: "unexpected_error",
    message: err.message
  });
});
