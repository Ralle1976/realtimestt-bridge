#!/usr/bin/env node

/**
 * stt-models.cjs - Model Management for STT Plugin
 *
 * Commands:
 * - list: Show all available models
 * - status: Show which models are downloaded
 * - download <model>: Download a specific model
 * - select <model>: Select a downloaded model
 * - remove <model>: Remove a downloaded model
 */

const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const {
  atomicWriteFile,
  finish,
  hasOwn,
  isPathWithin,
  isSymlink,
  pythonSpawn,
  readStdinJson,
  resolvePythonCommand
} = require("../lib/stt-runtime.cjs");

// Model definitions. hfId goes to faster-whisper, which resolves the short
// names itself; see REPO_OVERRIDES for where they are downloaded from.
// Keep in sync with stt_model_catalog.py (tests/test_model_catalog.py checks it).
// Speed values are CPU measurements from docs/visual-proof where measured,
// estimates for the rest; a GPU is much faster.
const MODELS = {
  // Standard Whisper models
  "tiny": {
    size: "75 MB",
    description: "Fastest, basic quality",
    hfId: "tiny",
    speed: "~1-3s (CPU)",
    recommended: true
  },
  "base": {
    size: "142 MB",
    description: "Good balance",
    hfId: "base",
    speed: "~2-6s (CPU)"
  },
  "small": {
    size: "466 MB",
    description: "Better quality",
    hfId: "small",
    speed: "~5-15s (CPU)"
  },
  "medium": {
    size: "1.5 GB",
    description: "High quality",
    hfId: "medium",
    speed: "~15-30s (CPU)"
  },
  "large-v3": {
    size: "3.1 GB",
    description: "Best quality (slow on CPU)",
    hfId: "large-v3",
    speed: "~30-60s (CPU)"
  },
  // Distilled/optimized models
  "distil-de": {
    size: "1.6 GB",
    // Historical name: this is the multilingual large-v3-turbo, not a
    // German-only distilled model. Measured ~16 s per 10 s of audio on a CPU.
    description: "Multilingual large-v3-turbo, good German (slow on CPU)",
    hfId: "large-v3-turbo",
    speed: "~16s (CPU)"
  },
  "distil-en": {
    size: "1.5 GB",
    description: "English only (distilled large-v3)",
    hfId: "distil-large-v3",
    speed: "~15s (CPU)"
  },
  "distil-large": {
    size: "1.5 GB",
    description: "English only (same download as distil-en)",
    hfId: "distil-large-v3",
    speed: "~15s (CPU)"
  }
};

// faster-whisper downloads most short names from Systran, these two from elsewhere
const REPO_OVERRIDES = {
  "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
  "distil-large-v3": "Systran/faster-distil-whisper-large-v3"
};

function getConfigDir() {
  const override = (process.env.STT_CONFIG_DIR || "").trim();
  return override || path.join(os.homedir(), ".config", "claude-stt");
}

function getSelectedModelFile() {
  return path.join(getConfigDir(), "selected_model");
}

// Cache directory of huggingface_hub, with its precedence
function getHfCacheDir() {
  const hubCache = (process.env.HF_HUB_CACHE || "").trim();
  if (hubCache) return hubCache;
  const legacyHubCache = (process.env.HUGGINGFACE_HUB_CACHE || "").trim();
  if (legacyHubCache) return legacyHubCache;
  const defaultHome = path.join(
    process.env.XDG_CACHE_HOME || path.join(os.homedir(), ".cache"),
    "huggingface"
  );
  const hfHome = (process.env.HF_HOME || "").trim() || defaultHome;
  return path.join(hfHome, "hub");
}

// Cache directory of a model
function getModelDir(model) {
  const repo = REPO_OVERRIDES[model.hfId] || (
    model.hfId.includes("/") ? model.hfId : `Systran/faster-whisper-${model.hfId}`
  );
  return path.join(getHfCacheDir(), `models--${repo.replace(/\//g, "--")}`);
}

function ensureConfigDir() {
  const configDir = getConfigDir();
  if (!fs.existsSync(configDir)) {
    fs.mkdirSync(configDir, { recursive: true, mode: 0o700 });
  }
}

function getSelectedModel() {
  const selectedFile = getSelectedModelFile();
  try {
    if (fs.existsSync(selectedFile) && !isSymlink(selectedFile)) {
      const value = fs.readFileSync(selectedFile, "utf8").trim();
      if (hasOwn(MODELS, value)) {
        return value;
      }
    }
  } catch {
    // Fallback to default on read error
  }
  return "tiny";
}

function setSelectedModel(modelKey) {
  if (typeof modelKey !== "string" || !hasOwn(MODELS, modelKey)) {
    return false;
  }
  ensureConfigDir();
  atomicWriteFile(getSelectedModelFile(), modelKey);
  return true;
}

// All cache directories that may hold the model: the repository faster-whisper
// downloads it from first, then the other repositories with the same weights.
function getCandidateModelDirs(modelKey) {
  if (typeof modelKey !== "string" || !hasOwn(MODELS, modelKey)) {
    return [];
  }
  const model = MODELS[modelKey];
  const cacheDir = getHfCacheDir();
  const hfId = model.hfId;
  const dirs = [getModelDir(model)];

  if (hfId.includes("/")) {
    dirs.push(path.join(cacheDir, `models--${hfId.replace(/\//g, "--")}`));
  } else {
    dirs.push(path.join(cacheDir, `models--Systran--faster-whisper-${hfId}`));
    dirs.push(path.join(cacheDir, `models--mobiuslabsgmbh--faster-whisper-${hfId}`));
    dirs.push(path.join(cacheDir, `models--openai--whisper-${hfId}`));
  }
  return [...new Set(dirs)];
}

function findDownloadedModelDir(modelKey) {
  for (const dir of getCandidateModelDirs(modelKey)) {
    if (fs.existsSync(dir)) {
      return dir;
    }
  }
  return null;
}

// A cache directory counts as downloaded only when it holds a snapshot with
// the model weights; a failed download leaves the directory behind without it.
function hasUsableSnapshot(modelDir) {
  const snapshotsDir = path.join(modelDir, "snapshots");
  if (!fs.existsSync(snapshotsDir)) return false;

  const hasModelFile = (dir) =>
    fs.readdirSync(dir).some((file) => file.startsWith("model") && file.endsWith(".bin"));
  try {
    return fs.readdirSync(snapshotsDir).some((revision) => hasModelFile(path.join(snapshotsDir, revision)));
  } catch {
    return false;
  }
}

function isModelDownloaded(modelKey) {
  return getCandidateModelDirs(modelKey).some(hasUsableSnapshot);
}

function listModels() {
  const selected = getSelectedModel();

  console.log("\n=== STT-MODELLE - Speech-to-Text Model Manager ===\n");
  console.log("Modell        | Grosse   | Speed        | Status   | Beschreibung");
  console.log("--------------|----------|--------------|----------|---------------------------");

  for (const [key, model] of Object.entries(MODELS)) {
    const downloaded = isModelDownloaded(key);
    const isSelected = key === selected;

    let status;
    if (isSelected && downloaded) {
      status = "[AKTIV] ";
    } else if (downloaded) {
      status = "[OK]    ";
    } else {
      status = "[-]     ";
    }

    const rec = model.recommended ? " *EMPFOHLEN*" : "";
    const name = key.padEnd(13);
    const size = model.size.padEnd(8);
    const speed = model.speed.padEnd(12);

    console.log(`${name} | ${size} | ${speed} | ${status} | ${model.description}${rec}`);
  }

  console.log("\n------------------------------------------------------------");
  console.log("Legende: [AKTIV] = Ausgewahlt, [OK] = Heruntergeladen, [-] = Nicht installiert");
  console.log(`\nAktuell ausgewahlt: ${selected}`);
  console.log("\nAktionen:");
  console.log('  Download:  /stt-models {"action": "download", "model": "tiny"}');
  console.log('  Auswahlen: /stt-models {"action": "select", "model": "tiny"}');
  console.log('  Entfernen: /stt-models {"action": "remove", "model": "tiny"}');
  console.log('  Status:    /stt-models {"action": "status"}');
  console.log("\nEmpfehlung: tiny (kleinster Download, schnellster Start)");
  console.log("Fuer Deutsch mit mehr Qualitaet: distil-de (~16s pro 10s Audio auf CPU)");
  console.log("");
}

function selectModel(modelKey) {
  if (typeof modelKey !== "string" || !hasOwn(MODELS, modelKey)) {
    return {
      success: false,
      error: "invalid_model",
      message: `Unbekanntes Modell '${String(modelKey)}'. Verfugbar: ${Object.keys(MODELS).join(", ")}`
    };
  }
  const model = MODELS[modelKey];

  if (!isModelDownloaded(modelKey)) {
    return {
      success: false,
      error: "not_downloaded",
      message: `Modell '${modelKey}' ist nicht heruntergeladen. Bitte zuerst herunterladen:\n  /stt-models {"action": "download", "model": "${modelKey}"}`
    };
  }

  setSelectedModel(modelKey);

  return {
    success: true,
    message: `Modell '${modelKey}' wurde ausgewahlt und ist jetzt aktiv.`,
    model: modelKey,
    info: {
      size: model.size,
      speed: model.speed,
      description: model.description
    }
  };
}

async function downloadModel(modelKey) {
  if (typeof modelKey !== "string" || !hasOwn(MODELS, modelKey)) {
    return {
      success: false,
      error: "invalid_model",
      message: `Unknown model '${String(modelKey)}'. Use /stt-models {"action": "list"} to see available models.`
    };
  }
  const model = MODELS[modelKey];

  if (isModelDownloaded(modelKey)) {
    return {
      success: true,
      message: `Model '${modelKey}' is already downloaded.`
    };
  }

  // Progress goes to stderr: stdout carries the JSON result only
  console.error(`\nDownloading model '${modelKey}' (${model.size})...`);
  console.error("This may take a few minutes depending on your connection.\n");

  // The HuggingFace ID comes from the table above, never from the caller.
  // The code reaches Python through stdin, never through a shell argument.
  const pythonCode = [
    "import sys",
    "try:",
    "    from faster_whisper import WhisperModel",
    `    model = WhisperModel("${model.hfId}", device="cpu", compute_type="int8")`,
    "    print('Download complete!')",
    "except Exception as e:",
    "    print(f'Error: {e}', file=sys.stderr)",
    "    sys.exit(1)"
  ].join("\n");

  try {
    const pythonCmd = resolvePythonCommand();
    const {
      command: spawnCommand,
      args: spawnArgs,
      options: spawnOptions
    } = pythonSpawn(pythonCmd, ["-"]);
    const progress = execFileSync(spawnCommand, spawnArgs, {
      ...spawnOptions,
      input: pythonCode,
      stdio: ["pipe", "pipe", "inherit"],
      timeout: 600000 // 10 minutes
    });
    process.stderr.write(progress);

    return {
      success: true,
      message: `Model '${modelKey}' downloaded successfully.`
    };
  } catch (error) {
    return {
      success: false,
      error: "download_failed",
      message: `Failed to download model '${modelKey}': ${error.message}`
    };
  }
}

function removeModel(modelKey) {
  if (typeof modelKey !== "string" || !hasOwn(MODELS, modelKey)) {
    return {
      success: false,
      error: "invalid_model",
      message: `Unknown model '${String(modelKey)}'.`
    };
  }

  const modelDir = findDownloadedModelDir(modelKey);
  if (!modelDir) {
    return {
      success: true,
      message: `Model '${modelKey}' is not downloaded.`
    };
  }

  const cacheDir = getHfCacheDir();
  if (!isPathWithin(modelDir, cacheDir)) {
    return {
      success: false,
      error: "unsafe_path",
      message: "Refusing to remove directory outside HuggingFace cache."
    };
  }

  try {
    fs.rmSync(modelDir, { recursive: true, force: true });

    if (getSelectedModel() === modelKey) {
      const replacement = Object.keys(MODELS).find((k) => isModelDownloaded(k)) || "tiny";
      setSelectedModel(replacement);
    }

    return {
      success: true,
      message: `Model '${modelKey}' removed successfully.`
    };
  } catch (error) {
    return {
      success: false,
      error: "remove_failed",
      message: `Failed to remove model: ${error.message}`
    };
  }
}

function getStatus() {
  const status = {};
  let totalDownloaded = 0;
  const selected = getSelectedModel();

  for (const key of Object.keys(MODELS)) {
    const downloaded = isModelDownloaded(key);
    status[key] = {
      downloaded,
      selected: key === selected,
      ...MODELS[key]
    };
    if (downloaded) totalDownloaded++;
  }

  return {
    success: true,
    selectedModel: selected,
    totalModels: Object.keys(MODELS).length,
    downloadedModels: totalDownloaded,
    models: status
  };
}

async function main() {
  const payload = await readStdinJson();
  const rawAction = payload.action === undefined || payload.action === null ? "list" : payload.action;
  const action = typeof rawAction === "string" ? rawAction.trim().toLowerCase() : "";
  const modelKey = typeof payload.model === "string" ? payload.model.trim() : null;

  let result;

  switch (action) {
    case "list":
      listModels();
      result = { success: true, action: "list" };
      break;

    case "status":
      result = getStatus();
      break;

    case "download":
      if (!modelKey) {
        result = {
          success: false,
          error: "missing_model",
          message: "Please specify a model to download: {\"action\": \"download\", \"model\": \"distil-de\"}"
        };
      } else {
        result = await downloadModel(modelKey);
      }
      break;

    case "remove":
      if (!modelKey) {
        result = {
          success: false,
          error: "missing_model",
          message: "Bitte Modell angeben: {\"action\": \"remove\", \"model\": \"tiny\"}"
        };
      } else {
        result = removeModel(modelKey);
      }
      break;

    case "select":
      if (!modelKey) {
        result = {
          success: false,
          error: "missing_model",
          message: "Bitte Modell angeben: {\"action\": \"select\", \"model\": \"distil-de\"}"
        };
      } else {
        result = selectModel(modelKey);
      }
      break;

    default:
      result = {
        success: false,
        error: "invalid_action",
        message: `Unbekannte Aktion '${String(rawAction)}'. Verfugbar: list, status, download, select, remove`
      };
  }

  finish(result);
}

// Only run when this file is the entry point; requiring it exposes MODELS so
// that a test can compare the Node table with stt_model_catalog.py.
if (require.main === module) {
  main().catch((err) => {
    console.error("Error:", err);
    process.exit(1);
  });
}

module.exports = { MODELS, REPO_OVERRIDES };
