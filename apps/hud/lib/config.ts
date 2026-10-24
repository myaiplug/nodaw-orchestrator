// Backend endpoints. Defaults follow the page's hostname so the HUD works from another device on the LAN.

function base(envValue: string | undefined, port: number): string {
  if (envValue) return envValue.replace(/\/$/, "");
  if (typeof window === "undefined") return `http://127.0.0.1:${port}`;
  return `${window.location.protocol === "https:" ? "https" : "http"}://${window.location.hostname}:${port}`;
}

export const agentsUrl = () => base(process.env.NEXT_PUBLIC_AGENTS_URL, 8720);
export const translatorUrl = () => base(process.env.NEXT_PUBLIC_TRANSLATOR_URL, 8710);
export const agentsWs = () => agentsUrl().replace(/^http/, "ws") + "/ws";

/** Map an absolute asset path inside a run workdir to the agents file endpoint. */
export function fileUrl(runId: string, path: string | undefined): string | null {
  if (!path) return null;
  const norm = path.replace(/\\/g, "/");
  const marker = `/${runId}/`;
  const at = norm.indexOf(marker);
  if (at < 0) return null;
  return `${agentsUrl()}/api/files/${runId}/${norm.slice(at + marker.length).split("/").map(encodeURIComponent).join("/")}`;
}
