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
