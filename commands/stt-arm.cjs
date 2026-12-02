#!/usr/bin/env node

const { spawn } = require("node:child_process");
const { join } = require("node:path");
const { writeFileSync, readFileSync, existsSync } = require("node:fs");

// Time the daemon gets to fail, e.g. when RealtimeSTT is not installed
const STARTUP_GRACE_MS = 1500;

async function readStdinJson() {
  const chunks = [];
  for await (const chunk of process.stdin) {
    chunks.push(chunk);
  }
  if (!chunks.length) return {};
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch (err) {
    console.error("Failed to parse JSON input:", err.message);
    process.exit(1);
  }
}

function isDaemonRunning(pidFile) {
  if (!existsSync(pidFile)) return false;
  const pid = Number(readFileSync(pidFile, "utf8").trim());
  if (!pid) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    // The daemon is gone, the PID file is a leftover
    return false;
  }
}

async function main() {
  const payload = await readStdinJson();
  const pluginRoot = join(__dirname, "..");
  const pidFile = join(pluginRoot, "stt_daemon.pid");

  if (isDaemonRunning(pidFile)) {
    const resp = {
      success: false,
      message: "STT daemon already armed. Use /stt-disarm first."
    };
    process.stdout.write(JSON.stringify(resp, null, 2));
    return;
  }

  const env = {
    ...process.env,
    STT_LANGUAGE: payload.language || "",
    STT_TRIGGER_PREFIX: (payload.trigger_prefix || "claude schreibe").toLowerCase(),
    STT_STOP_WORD: "claude stop"
  };

  // spawn, not execFile: with execFile this process stayed alive for as long
  // as the daemon ran, and the command never returned.
  const child = spawn("python3", ["stt_daemon.py"], {
    cwd: pluginRoot,
    env,
    detached: true,
    stdio: "ignore"
  });

  // A daemon that dies at once must not be stored as armed; its PID file
  // would block every later start.
  let timer;
  const failure = await new Promise((resolve) => {
    child.once("exit", (code) => resolve(`exit code ${code}`));
    child.once("error", (err) => resolve(err.message));
    timer = setTimeout(() => resolve(null), STARTUP_GRACE_MS);
  });
  clearTimeout(timer);
  child.unref();

  if (failure !== null) {
    const resp = {
      success: false,
      error: "daemon_start_failed",
      message: `STT daemon could not start (${failure}), see stt_daemon.log in the plugin directory.`
    };
    process.stdout.write(JSON.stringify(resp, null, 2));
    return;
  }

  writeFileSync(pidFile, String(child.pid), { encoding: "utf8" });

  const resp = {
    success: true,
    message: "RealtimeSTT daemon armed.",
    pid: child.pid,
    trigger_prefix: env.STT_TRIGGER_PREFIX
  };
  process.stdout.write(JSON.stringify(resp, null, 2));
}

main().catch((err) => {
  console.error("Unexpected error in stt-arm command:", err);
  process.exit(1);
});
