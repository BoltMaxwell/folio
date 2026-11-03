declare const __FOLIO_DEFAULT_PROJECT__: string;

export function currentProject(): string {
  return typeof window === 'undefined' ? __FOLIO_DEFAULT_PROJECT__ :
    new URLSearchParams(window.location.search).get('project') || __FOLIO_DEFAULT_PROJECT__;
}

export function projectUrl(url: string): string {
  if (!url.startsWith('/latex-api/') || url.startsWith('/latex-api/p/')) return url;
  return '/latex-api/p/' + encodeURIComponent(currentProject()) + '/' + url.slice('/latex-api/'.length);
}

export function paperFetch(url: string, options?: RequestInit): Promise<Response> {
  return fetch(projectUrl(url), options);
}

// JSON call to the paper's local API: GET without a body, POST (with the write header) with one. Throws the server's
// `{error}` message on a non-2xx response.
export async function api<T>(path: string, body?: unknown): Promise<T> {
  const r = await paperFetch('/latex-api/' + path, body === undefined ? {cache: 'no-store'} : {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Folio-Write': '1'}, body: JSON.stringify(body)});
  const value: unknown = await r.json();
  if (!r.ok) throw Error(value && typeof value === 'object' && 'error' in value ? String(value.error) : 'Request failed');
  return value as T;
}
