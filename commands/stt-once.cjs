#!/usr/bin/env node

/**
 * stt-once.cjs - Speech-to-Text for Claude Code
 *
 * Providers:
 * - "fast" (default): faster-whisper with tiny model (~2-3 sec, offline, free)
 * - "local": RealtimeSTT/Whisper (slow, offline)
 * - "cloud": OpenAI Whisper API (requires OPENAI_API_KEY, ~1-2 sec)
 *
 * Recommended: "fast" for CPU-only systems without API keys
 */

const { execFile } = require("node:child_process");
const path = require("path");

// Provider script mapping
const PROVIDER_SCRIPTS = {
  fast: "stt_fast_local.py",
  local: "stt_once.py",
  cloud: "stt_cloud.py"
};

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

function runPythonScript(script, payload) {
  return new Promise((resolve) => {
    const scriptPath = path.join(__dirname, "..", script);

    // Build environment
    const env = {
      ...process.env,
      STT_LANGUAGE: payload.language || "",
      STT_MAX_SECONDS: payload.max_seconds != null ? String(payload.max_seconds) : "60",
      STT_SILENCE_THRESHOLD: payload.silence_threshold != null ? String(payload.silence_threshold) : "2.0",
      STT_MODEL: payload.model || "tiny"
    };

    // For RealtimeSTT compatibility
    if (payload.silence_timeout != null) {
      env.STT_SILENCE_TIMEOUT = String(payload.silence_timeout);
    }

    const child = execFile(
      "python3",
      [scriptPath],
      {
        cwd: path.join(__dirname, ".."),
        maxBuffer: 10 * 1024 * 1024,
        timeout: 180000, // 3 minutes max
        env: env
      },
      (error, stdout, stderr) => {
        if (error) {
          if (error.code === "ENOENT") {
            resolve({
              ok: false,
              type: "missing",
              message: `python3 or ${script} not found.`
            });
          } else if (error.killed) {
            resolve({
              ok: false,
              type: "timeout",
              message: "Recording/transcription timed out."
            });
          } else {
            resolve({
              ok: false,
              type: "error",
              message: stderr.toString().trim() || error.message
            });
          }
        } else {
          try {
            const data = JSON.parse(stdout.toString() || "{}");
            resolve({ ok: true, data });
          } catch (err) {
            resolve({
              ok: false,
              type: "parse_error",
              message: `Parse error: ${stdout.toString().trim()}`
            });
          }
        }
      }
    );

    child.on("error", (err) => {
      if (err.code === "ENOENT") {
        resolve({
          ok: false,
          type: "missing",
          message: "python3 not found."
        });
      }
    });
  });
}

async function main() {
  const payload = await readStdinJson();

  // Default to fast provider (faster-whisper with tiny model)
  let provider = (payload.provider || "fast").toLowerCase();

  // Aliases
  if (provider === "openai" || provider === "whisper-api") {
    provider = "cloud";
  }
  if (provider === "offline" || provider === "faster-whisper") {
    provider = "fast";
  }
  if (provider === "realtimestt") {
    provider = "local";
  }

  const script = PROVIDER_SCRIPTS[provider];

  if (!script) {
    const response = {
      success: false,
      error_type: "invalid_provider",
      message: `Unknown provider "${provider}". Available: fast (recommended), local, cloud`,
      retryable: false
    };
    process.stdout.write(JSON.stringify(response, null, 2));
    process.exit(1);
  }

  console.error(`STT Provider: ${provider} (${script})`);

  const result = await runPythonScript(script, payload);

  if (!result.ok) {
    const response = {
      success: false,
      error_type: result.type,
      message: result.message,
      provider: provider,
      retryable: false
    };
    process.stdout.write(JSON.stringify(response, null, 2));
    process.exit(1);
  }

  const data = result.data || {};

  if (data.success === false) {
    const response = {
      success: false,
      error_type: data.error || "error",
      message: data.message || "Unknown error",
      provider: provider,
      retryable: false
    };
    process.stdout.write(JSON.stringify(response, null, 2));
    process.exit(1);
  }

  const response = {
    success: true,
    transcript: data.transcript || "",
    provider: data.provider || provider,
    processing_time: data.processing_time || null,
    model: data.model || null
  };
  process.stdout.write(JSON.stringify(response, null, 2));
}

main().catch((err) => {
  console.error("Unexpected error:", err);
  process.exit(1);
});
