const { contextBridge } = require("electron");

contextBridge.exposeInMainWorld("nodaw", {
  platform: process.platform,
  versions: process.versions,
});
