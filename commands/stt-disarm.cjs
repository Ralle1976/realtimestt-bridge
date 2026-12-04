#!/usr/bin/env node

const { join } = require("node:path");
const { existsSync, unlinkSync } = require("node:fs");
const {
  finish,
  isProcessRunning,
  isSymlink,
  readPidFile
} = require("../lib/stt-runtime.cjs");

async function main() {
  const pluginRoot = join(__dirname, "..");
  const pidFile = (process.env.STT_ARM_PID_FILE || "").trim() || join(pluginRoot, "stt_daemon.pid");

  // Stopping what is not running leaves the desired state in place: success,
  // like /stt-hotkey-stop. A caller that runs disarm twice must not see an
  // error the second time.
  if (!existsSync(pidFile)) {
    finish({
      success: true,
      message: "No STT daemon is armed; nothing to disarm."
    });
    return;
  }

  if (isSymlink(pidFile)) {
    finish({
      success: false,
      error_type: "unsafe_pid_file",
      message: "Refusing to read symlink PID file."
    });
    return;
  }

  const pid = readPidFile(pidFile);
  let signaled = false;

  if (pid !== null && isProcessRunning(pid)) {
    try {
      process.kill(pid, "SIGTERM");
      signaled = true;
    } catch {
      // Ignore, process may already have exited
    }
  }

  try {
    unlinkSync(pidFile);
  } catch {
    // Ignore
  }

  finish({
    success: true,
    message: "RealtimeSTT daemon disarmed.",
    pid: pid,
    signaled: signaled
  });
}

main().catch((err) => {
  console.error("Unexpected error in stt-disarm command:", err);
  process.exit(1);
});
