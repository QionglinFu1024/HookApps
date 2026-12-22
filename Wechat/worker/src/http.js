export class HttpError extends Error {
  constructor(status, code) { super(code); this.status = status; this.code = code; }
}
export function json(value, status = 200) {
  return new Response(JSON.stringify(value), { status, headers: {
    'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'private, no-store',
  } });
}
export async function bodyJSON(request, maxBytes = 16384) {
  if (!request.headers.get('content-type')?.startsWith('application/json'))
    throw new HttpError(415, 'json_required');
  const reader = request.body?.getReader();
  if (!reader) throw new HttpError(400, 'body_required');
  const chunks = []; let length = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    length += value.byteLength;
    if (length > maxBytes) { await reader.cancel(); throw new HttpError(413, 'body_too_large'); }
    chunks.push(value);
  }
  const bytes = new Uint8Array(length); let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
  try {
    const data = JSON.parse(new TextDecoder().decode(bytes));
    if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error();
    return data;
  } catch { throw new HttpError(400, 'invalid_json'); }
}
export function secure(response) {
  const result = new Response(response.body, response);
  result.headers.set('X-Content-Type-Options', 'nosniff');
  result.headers.set('Referrer-Policy', 'no-referrer');
  result.headers.set('X-Frame-Options', 'DENY');
  result.headers.set('Strict-Transport-Security', 'max-age=31536000');
  result.headers.set('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'");
  return result;
}
export function validID(id) {
  if (typeof id !== 'string' || !/^[a-zA-Z0-9_-]{8,80}$/.test(id))
    throw new HttpError(400, 'invalid_release_id');
  return id;
}
