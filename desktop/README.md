# NoDAW Orchestrator Desktop

Electron shell for the local-first NoDAW Orchestrator.

## Development

```bash
cd desktop
npm install
npm start
```

Requires the Python services to be runnable (see root README). The shell launches them in dry-run mode and opens the HUD at localhost:3000.

## Windows build

```bash
cd desktop
npm install
npm run build:win
```

Produces an NSIS installer in `../dist`. Custom `installer.nsi` provides dark cyber-HUD styling (void backgrounds, cyan/magenta accents).

Place `icon.ico`, `icon.png`, `header.bmp`, and `sidebar.bmp` in this folder before building for branded assets.

## Notes

- Python translator and agents are launched as child processes. For a fully self-contained EXE, package them with PyInstaller and point the spawn paths at the bundled binaries.
- The HUD falls back to its built-in simulator if the services are unavailable.
