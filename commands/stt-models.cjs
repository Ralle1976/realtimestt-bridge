#!/usr/bin/env node

/**
 * stt-models.cjs - Model Management for STT Plugin
 *
 * Commands:
 * - list: Show all available models
 * - status: Show which models are downloaded
 * - download <model>: Download a specific model
 * - remove <model>: Remove a downloaded model
 */

const { execSync } = require("node:child_process");
const fs = require("fs");
const path = require("path");
const os = require("os");

// Config directory for selected model
const CONFIG_DIR = path.join(os.homedir(), ".config", "claude-stt");
const SELECTED_MODEL_FILE = path.join(CONFIG_DIR, "selected_model");

// Model definitions. hfId goes to faster-whisper, which resolves the short
// names itself; see REPO_OVERRIDES for where they are downloaded from.
const MODELS = {
  // Standard Whisper models
  "tiny": {
    size: "39 MB",
    description: "Fastest, basic quality",
    hfId: "tiny",
    speed: "~2-3s"
  },
  "base": {
    size: "142 MB",
    description: "Good balance",
    hfId: "base",
    speed: "~4-6s"
  },
  "small": {
    size: "466 MB",
    description: "Better quality",
    hfId: "small",
    speed: "~10-15s"
  },
  "medium": {
    size: "1.5 GB",
    description: "High quality",
    hfId: "medium",
    speed: "~20-30s"
  },
  "large-v3": {
    size: "3.1 GB",
    description: "Best quality (slow on CPU)",
    hfId: "large-v3",
    speed: "~40-60s"
  },
  // Distilled/optimized models
  "distil-de": {
    size: "1.6 GB",
    description: "BEST for German! Turbo-optimiert, 8x schneller",
    hfId: "large-v3-turbo",
    speed: "~0.5-1s",
    recommended: true
  },
  "distil-en": {
    size: "1.5 GB",
    description: "BEST for English! 6x faster than large",
    hfId: "distil-large-v3",
    speed: "~0.5-1s"
  },
  "distil-large": {
    size: "1.5 GB",
    description: "Multilingual distilled model",
    hfId: "distil-large-v3",
    speed: "~0.5-1s"
  }
};

// faster-whisper downloads most short names from Systran, these two from elsewhere
const REPO_OVERRIDES = {
  "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
  "distil-large-v3": "Systran/faster-distil-whisper-large-v3"
};

// Cache directory of huggingface_hub, with its precedence
function getHfCacheDir() {
  if (process.env.HF_HUB_CACHE) return process.env.HF_HUB_CACHE;
  if (process.env.HUGGINGFACE_HUB_CACHE) return process.env.HUGGINGFACE_HUB_CACHE;
  const defaultHome = path.join(process.env.XDG_CACHE_HOME || path.join(os.homedir(), ".cache"), "huggingface");
  const hfHome = process.env.HF_HOME || defaultHome;
  return path.join(hfHome, "hub");
}

// Cache directory of a model
function getModelDir(model) {
  const repo = REPO_OVERRIDES[model.hfId] || (
    model.hfId.includes("/") ? model.hfId : `Systran/faster-whisper-${model.hfId}`
  );
  return path.join(getHfCacheDir(), `models--${repo.replace("/", "--")}`);
}

// Ensure config directory exists
function ensureConfigDir() {
  if (!fs.existsSync(CONFIG_DIR)) {
    fs.mkdirSync(CONFIG_DIR, { recursive: true });
  }
}

// Get currently selected model
function getSelectedModel() {
  if (fs.existsSync(SELECTED_MODEL_FILE)) {
    return fs.readFileSync(SELECTED_MODEL_FILE, "utf8").trim();
  }
  return "tiny"; // Default
}

// Set selected model
function setSelectedModel(modelKey) {
  ensureConfigDir();
  fs.writeFileSync(SELECTED_MODEL_FILE, modelKey);
}

// Check if model is downloaded: only a snapshot with model.bin is usable,
// a failed download leaves the directory behind without it
function isModelDownloaded(modelKey) {
  const model = MODELS[modelKey];
  if (!model) return false;

  const snapshotsDir = path.join(getModelDir(model), "snapshots");
  if (!fs.existsSync(snapshotsDir)) return false;

  const hasModelFile = (dir) =>
    fs.readdirSync(dir).some((file) => file.startsWith("model") && file.endsWith(".bin"));
  try {
    return fs.readdirSync(snapshotsDir).some((revision) => hasModelFile(path.join(snapshotsDir, revision)));
  } catch {
    return false;
  }
}

// List all models with status
function listModels() {
  const selected = getSelectedModel();

  console.log("\n=== STT-MODELLE - Speech-to-Text Model Manager ===\n");
  console.log("Modell        | Grosse   | Speed    | Status   | Beschreibung");
  console.log("--------------|----------|----------|----------|---------------------------");

  for (const [key, model] of Object.entries(MODELS)) {
    const downloaded = isModelDownloaded(key);
    const isSelected = key === selected;

    // Status indicator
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
    const speed = model.speed.padEnd(8);

    console.log(`${name} | ${size} | ${speed} | ${status} | ${model.description}${rec}`);
  }

  console.log("\n------------------------------------------------------------");
  console.log("Legende: [AKTIV] = Ausgewahlt, [OK] = Heruntergeladen, [-] = Nicht installiert");
  console.log(`\nAktuell ausgewahlt: ${selected}`);
  console.log("\nAktionen:");
  console.log('  Download:  /stt-models {"action": "download", "model": "distil-de"}');
  console.log('  Auswahlen: /stt-models {"action": "select", "model": "distil-de"}');
  console.log('  Entfernen: /stt-models {"action": "remove", "model": "tiny"}');
  console.log('  Status:    /stt-models {"action": "status"}');
  console.log("\nEmpfehlung fur Deutsch: distil-de (schnell & genau)");
  console.log("");
}

// Select a model (must be downloaded first)
function selectModel(modelKey) {
  const model = MODELS[modelKey];
  if (!model) {
    return {
      success: false,
      error: "invalid_model",
      message: `Unbekanntes Modell '${modelKey}'. Verfugbar: ${Object.keys(MODELS).join(", ")}`
    };
  }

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

// Download a model
async function downloadModel(modelKey) {
  const model = MODELS[modelKey];
  if (!model) {
    return {
      success: false,
      error: "invalid_model",
      message: `Unknown model '${modelKey}'. Use /stt-models {"action": "list"} to see available models.`
    };
  }

  if (isModelDownloaded(modelKey)) {
    return {
      success: true,
      message: `Model '${modelKey}' is already downloaded.`
    };
  }

  // Progress goes to stderr: stdout carries the JSON result only
  console.error(`\nDownloading model '${modelKey}' (${model.size})...`);
  console.error("This may take a few minutes depending on your connection.\n");

  // Use Python to download via faster-whisper
  const pythonCode = `
import sys
try:
    from faster_whisper import WhisperModel
    print(f"Loading model: ${model.hfId}")
    model = WhisperModel("${model.hfId}", device="cpu", compute_type="int8")
    print("Download complete!")
except Exception as e:
    print(f"Error: {e}", file=sys.stderr)
    sys.exit(1)
`;

  try {
    const progress = execSync(`python3 -c '${pythonCode}'`, {
      stdio: ["ignore", "pipe", "inherit"],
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

// Remove a model
function removeModel(modelKey) {
  const model = MODELS[modelKey];
  if (!model) {
    return {
      success: false,
      error: "invalid_model",
      message: `Unknown model '${modelKey}'.`
    };
  }

  if (!isModelDownloaded(modelKey)) {
    return {
      success: true,
      message: `Model '${modelKey}' is not downloaded.`
    };
  }

  const modelDir = getModelDir(model);

  try {
    fs.rmSync(modelDir, { recursive: true, force: true });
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

// Get status of all models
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

// Read stdin JSON
async function readStdinJson() {
  const chunks = [];
  for await (const chunk of process.stdin) {
    chunks.push(chunk);
  }
  if (!chunks.length) return {};
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch (err) {
    return {};
  }
}

// Main
async function main() {
  const payload = await readStdinJson();
  const action = (payload.action || "list").toLowerCase();
  const modelKey = payload.model;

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
        message: `Unbekannte Aktion '${action}'. Verfugbar: list, status, download, select, remove`
      };
  }

  process.stdout.write(JSON.stringify(result, null, 2));
}

main().catch((err) => {
  console.error("Error:", err);
  process.exit(1);
});
