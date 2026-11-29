// Use a headless Chrome that is already installed (Playwright's) when there is one, so nothing extra is downloaded.
import { existsSync, readdirSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";

export const browserExecutable = () => {
  if (process.env.CHROME_PATH) return process.env.CHROME_PATH;
  for (const cache of [path.join(homedir(), "Library/Caches/ms-playwright"), path.join(homedir(), ".cache/ms-playwright")]) {
    if (!existsSync(cache)) continue;
    for (const dir of readdirSync(cache).filter((d) => d.startsWith("chromium_headless_shell-")).sort().reverse())
      for (const platform of ["chrome-headless-shell-mac-arm64", "chrome-headless-shell-mac-x64", "chrome-headless-shell-linux64"]) {
        const bin = path.join(cache, dir, platform, "chrome-headless-shell");
        if (existsSync(bin)) return bin;
      }
  }
  return null; // Remotion downloads its own
};
