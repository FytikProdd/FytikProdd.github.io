const MAX_BODY_BYTES = 10_000;
const RATE_LIMIT_MAX = 5;
const RATE_LIMIT_WINDOW_MS = 60_000;
const MAX_RATE_LIMIT_KEYS = 5_000;
const rateLimitBuckets = new Map();

function isRateLimited(key) {
  const now = Date.now();
  if (rateLimitBuckets.size >= MAX_RATE_LIMIT_KEYS) {
    for (const [bucketKey, entries] of rateLimitBuckets) {
      const freshEntries = entries.filter((timestamp) => now - timestamp < RATE_LIMIT_WINDOW_MS);
      if (freshEntries.length) {
        rateLimitBuckets.set(bucketKey, freshEntries);
      } else {
        rateLimitBuckets.delete(bucketKey);
      }
    }
    if (rateLimitBuckets.size >= MAX_RATE_LIMIT_KEYS) {
      let removed = 0;
      for (const bucketKey of rateLimitBuckets.keys()) {
        rateLimitBuckets.delete(bucketKey);
        removed += 1;
        if (removed >= 1000) break;
      }
    }
  }
  const timestamps = (rateLimitBuckets.get(key) || []).filter((timestamp) => now - timestamp < RATE_LIMIT_WINDOW_MS);
  if (timestamps.length >= RATE_LIMIT_MAX) {
    rateLimitBuckets.set(key, timestamps);
    return true;
  }
  timestamps.push(now);
  rateLimitBuckets.set(key, timestamps);
  return false;
}

const FIELD_LIMITS = {
  name: 80,
  contact: 120,
  car: 120,
  estimate: 500,
  comment: 1500,
  website: 200,
  page: 300,
};

function clean(value, limit) {
  return String(value || '')
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, '')
    .trim()
    .slice(0, limit);
}

function exceedsFieldLimits(input) {
  return Object.entries(FIELD_LIMITS).some(([field, limit]) => {
    const value = input[field];
    return typeof value === 'string' && value.length > limit;
  });
}

async function readJsonWithLimit(request) {
  if (!request.body) return {};
  const reader = request.body.getReader();
  const decoder = new TextDecoder();
  let total = 0;
  let text = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > MAX_BODY_BYTES) {
      throw new Error('payload_too_large');
    }
    text += decoder.decode(value, { stream: true });
  }
  text += decoder.decode();
  return JSON.parse(text);
}

function allowedOrigin(env, requestOrigin) {
  const configured = String(env.ALLOWED_ORIGIN || '').trim();
  if (!configured || configured === '*') return null;
  const origins = configured.split(',').map((origin) => origin.trim()).filter(Boolean);
  return requestOrigin && origins.includes(requestOrigin) ? requestOrigin : null;
}

function corsHeaders(env, request) {
  const requestOrigin = request.headers.get('Origin') || '';
  const origin = allowedOrigin(env, requestOrigin);
  if (!origin) return null;
  return {
    'Access-Control-Allow-Origin': origin,
    'Access-Control-Allow-Methods': 'POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type',
    'Access-Control-Max-Age': '86400',
    Vary: 'Origin',
  };
}

function jsonResponse(status, body, headers = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      ...headers,
    },
  });
}

async function sendTelegramMessage(env, text) {
  const response = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      chat_id: env.TELEGRAM_CHAT_ID,
      text,
      disable_web_page_preview: true,
    }),
  });
  if (!response.ok) {
    throw new Error(`Telegram API returned ${response.status}`);
  }
}

export default {
  async fetch(request, env) {
    const cors = corsHeaders(env, request);

    if (request.method === 'OPTIONS') {
      if (!cors) return new Response(null, { status: 403 });
      return new Response(null, { status: 204, headers: cors });
    }

    if (request.method !== 'POST') {
      return jsonResponse(405, { ok: false, error: 'method_not_allowed' }, cors || {});
    }

    if (!request.headers.get('Origin') || !cors) {
      return jsonResponse(403, { ok: false, error: 'origin_not_allowed' });
    }

    if (isRateLimited(request.headers.get('CF-Connecting-IP') || 'unknown')) {
      return jsonResponse(429, { ok: false, error: 'rate_limited' }, cors || {});
    }

    const contentLength = Number(request.headers.get('Content-Length') || 0);
    if (contentLength > MAX_BODY_BYTES) {
      return jsonResponse(413, { ok: false, error: 'payload_too_large' }, cors || {});
    }

    let input;
    try {
      input = await readJsonWithLimit(request);
    } catch (error) {
      const status = error instanceof Error && error.message === 'payload_too_large' ? 413 : 400;
      const code = status === 413 ? 'payload_too_large' : 'invalid_json';
      return jsonResponse(status, { ok: false, error: code }, cors || {});
    }
    if (!input || typeof input !== 'object' || Array.isArray(input)) {
      return jsonResponse(400, { ok: false, error: 'invalid_json' }, cors || {});
    }

    const lead = Object.fromEntries(
      Object.entries(FIELD_LIMITS).map(([field, limit]) => [field, clean(input[field], limit)])
    );

    if (lead.website) {
      return jsonResponse(200, { ok: true }, cors || {});
    }

    if (exceedsFieldLimits(input)) {
      return jsonResponse(400, { ok: false, error: 'field_too_long' }, cors || {});
    }

    if (!lead.name || !lead.contact || !lead.car) {
      return jsonResponse(400, { ok: false, error: 'missing_required_fields' }, cors || {});
    }

    if (!env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_CHAT_ID) {
      return jsonResponse(500, { ok: false, error: 'worker_not_configured' }, cors || {});
    }

    const businessName = clean(env.BUSINESS_NAME, 80) || 'DetailPro';
    const text = [
      `Заявка с сайта ${businessName}`,
      `Имя: ${lead.name}`,
      `Контакт: ${lead.contact}`,
      `Автомобиль: ${lead.car}`,
      `Расчёт: ${lead.estimate || 'не выбран'}`,
      `Комментарий: ${lead.comment || '—'}`,
      lead.page ? `Страница: ${lead.page}` : '',
    ].filter(Boolean).join('\n').slice(0, 3900);

    try {
      await sendTelegramMessage(env, text);
    } catch (error) {
      console.error(error instanceof Error ? error.message : 'Telegram delivery failed');
      return jsonResponse(502, { ok: false, error: 'telegram_delivery_failed' }, cors || {});
    }

    return jsonResponse(200, { ok: true }, cors || {});
  },
};
