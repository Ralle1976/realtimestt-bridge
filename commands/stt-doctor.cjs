#!/usr/bin/env node

/**
 * stt-doctor.cjs - Is this machine ready to record?
 *
 * Runs stt_doctor.py and returns its report: one check per thing a recording
 * needs, which providers are ready and what to do about the rest.
 */

const { execFile } = require("node:child_process");
const path = require("node:path");
const {
  finish,
  pythonSpawn,
  readStdinJson,
  resolvePythonCommand,
  validatePositiveNumber
} = require("../lib/stt-runtime.cjs");

const PROVIDERS = ["fast", "local", "cloud", "hotkey"];
const DEFAULT_LEVEL_SECONDS = 3;
const MAX_LEVEL_SECONDS = 10; // the limit stt_doctor.py enforces as well

function refuse(errorType, message) {
  return finish({ success: false, error_type: errorType, message, retryable: false });
}

function runDoctor(env) {
  return new Promise((resolve) => {
    const pythonCmd = resolvePythonCommand();
    const scriptPath = path.join(__dirname, "..", "stt_doctor.py");
    const { command, args, options } = pythonSpawn(pythonCmd, [scriptPath]);

    execFile(
      command,
      args,
      { ...options, cwd: path.join(__dirname, ".."), timeout: 60000, maxBuffer: 1024 * 1024, env },
      (error, stdout, stderr) => {
        if (error) {
          if (error.code === "ENOENT") {
            resolve({
              ok: false,
              type: "missing",
              message: `${pythonCmd} not found. Install Python 3.9 or newer, or set STT_PYTHON to its executable.`
            });
          } else if (error.killed) {
            resolve({ ok: false, type: "timeout", message: "The check timed out." });
          } else {
            // The last line of the traceback is the error; what follows is for the user to do.
            const lastLine = stderr.toString().trim().split("\n").pop() || error.message;
            const detail = lastLine.replace(/\.$/, "");
            resolve({
              ok: false,
              type: "error",
              message:
                `${pythonCmd} could not run the check: ${detail}. ` +
                "Install Python 3.9 or newer, or set STT_PYTHON to a working interpreter."
            });
          }
          return;
        }
        try {
          resolve({ ok: true, data: JSON.parse(stdout.toString()) });
        } catch {
          resolve({
            ok: false,
            type: "parse_error",
            message: `The check did not answer JSON: ${stdout.toString().trim().slice(0, 500)}`
          });
        }
      }
    );
  });
}

function given(value) {
  return value !== undefined && value !== null && value !== "";
}

async function main() {
  const input = await readStdinJson({ strict: true });
  if (!input.ok) {
    return refuse(input.error, input.message);
  }
  const payload = input.data;

  const rawProvider = given(payload.provider) ? payload.provider : "fast";
  if (typeof rawProvider !== "string") {
    return refuse("invalid_provider", "Invalid 'provider': expected a string.");
  }
  const provider = rawProvider.trim().toLowerCase() || "fast";
  if (!PROVIDERS.includes(provider)) {
    return refuse(
      "invalid_provider",
      `Unknown provider "${provider}". Available: ${PROVIDERS.join(", ")}`
    );
  }

  const measure = payload.microphone === true;
  if (given(payload.microphone) && typeof payload.microphone !== "boolean") {
    return refuse("invalid_input", "Invalid 'microphone': expected true or false.");
  }
  const seconds = validatePositiveNumber(payload.seconds, {
    name: "seconds",
    min: 1,
    max: MAX_LEVEL_SECONDS,
    defaultValue: DEFAULT_LEVEL_SECONDS
  });
  if (!seconds.ok) {
    return refuse("invalid_input", seconds.message);
  }
  // Seconds name a measurement; without the microphone the caller would wait for one.
  if (given(payload.seconds) && !measure) {
    return refuse("invalid_input", "Invalid 'seconds': measuring the level needs \"microphone\": true.");
  }

  const result = await runDoctor({
    ...process.env,
    STT_DOCTOR_PROVIDER: provider,
    STT_DOCTOR_LEVEL_SECONDS: String(measure ? seconds.value : 0)
  });
  if (!result.ok) {
    return refuse(result.type, result.message);
  }

  const report = result.data;
  if (!report || !Array.isArray(report.checks)) {
    // The check answered an error of its own, such as invalid input or a crash.
    return refuse(report && report.error ? report.error : "error", (report && report.message) || "Unknown error");
  }
  return finish(report);
}

main().catch((err) => {
  console.error("Unexpected error:", err);
  process.exit(1);
});
