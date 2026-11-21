const { app, BrowserWindow, shell } = require("electron");
const path = require("path");
const { spawn } = require("child_process");

let mainWindow;
let pythonProcesses = [];

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1100,
    minHeight: 700,
    backgroundColor: "#040406",
    titleBarStyle: "hiddenInset",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      nodeIntegration: false,
      contextIsolation: true,
    },
    icon: path.join(__dirname, "icon.png"),
  });

  // Load the local HUD. Assumes services are running or falls back to simulator.
  mainWindow.loadURL("http://localhost:3000");

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: "deny" };
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

function startPythonServices() {
  const repoRoot = path.resolve(__dirname, "..");
  const isWin = process.platform === "win32";

  const translatorCmd = isWin
    ? ["python", "-m", "nodaw_translator.api"]
    : ["python3", "-m", "nodaw_translator.api"];

  const agentsCmd = isWin
    ? ["python", "-m", "nodaw_agents.server"]
    : ["python3", "-m", "nodaw_agents.server"];

  const env = {
    ...process.env,
    NODAW_DRY_RUN: "1",
    NODAW_HOST: "127.0.0.1",
  };

  try {
    const translator = spawn(translatorCmd[0], translatorCmd.slice(1), {
      cwd: path.join(repoRoot, "packages/translator"),
      env,
      stdio: "ignore",
    });
    pythonProcesses.push(translator);

    const agents = spawn(agentsCmd[0], agentsCmd.slice(1), {
      cwd: path.join(repoRoot, "packages/agents"),
      env,
      stdio: "ignore",
    });
    pythonProcesses.push(agents);
  } catch (err) {
    console.error("Failed to start Python services:", err);
  }
}

app.whenReady().then(() => {
  startPythonServices();
  // Give services a moment to bind
  setTimeout(createWindow, 1200);
});

app.on("window-all-closed", () => {
  pythonProcesses.forEach((p) => {
    try {
      p.kill();
    } catch (_) {}
  });
  if (process.platform !== "darwin") app.quit();
});

app.on("activate", () => {
  if (BrowserWindow.getAllWindows().length === 0) createWindow();
});
