import { describe, expect, it, beforeEach } from 'vitest';
import { operation } from '../test/specs';
import {
  API_KEYS_STORAGE_KEY,
  apiKeyHeader,
  MASKED_KEY,
  maskKeyHeader,
  primaryScheme,
  readApiKeys,
  writeApiKeys,
} from './apiKey';

beforeEach(() => {
  window.sessionStorage.clear();
  window.localStorage.clear();
});

describe('API keys (C10 try_it.api_key)', () => {
  it('reads the scheme from the spec: x-api-key on post-knn-search, none elsewhere', () => {
    expect(primaryScheme(operation('post-knn-search'))).toMatchObject({
      scheme: 'ApiKeyAuth',
      in: 'header',
      name: 'x-api-key',
    });
    expect(primaryScheme(operation('get-v3-texts'))).toBeNull();
  });

  it("sends the visitor's key, else the demo key, else nothing", () => {
    const knn = operation('post-knn-search');
    expect(apiKeyHeader(knn, {}, '')).toBeNull();
    expect(apiKeyHeader(knn, { ApiKeyAuth: ' sfr_mine ' }, 'sfr_demo')).toEqual({
      name: 'x-api-key',
      value: 'sfr_mine',
    });
    expect(apiKeyHeader(knn, {}, 'sfr_demo')).toEqual({ name: 'x-api-key', value: 'sfr_demo' });
    // An operation that declares no scheme sends only the demo key, in X-API-Key (C10 api_key.header).
    const texts = operation('get-v3-texts');
    expect(apiKeyHeader(texts, { ApiKeyAuth: 'sfr_mine' }, '')).toBeNull();
    expect(apiKeyHeader(texts, {}, 'sfr_demo')).toEqual({ name: 'X-API-Key', value: 'sfr_demo' });
  });

  it('keeps keys in sessionStorage only, and forgets an emptied one', () => {
    writeApiKeys({ ApiKeyAuth: 'sfr_mine' });
    expect(window.sessionStorage.getItem(API_KEYS_STORAGE_KEY)).toBe('{"ApiKeyAuth":"sfr_mine"}');
    expect(window.localStorage.length).toBe(0);
    expect(readApiKeys()).toEqual({ ApiKeyAuth: 'sfr_mine' });
    writeApiKeys({ ApiKeyAuth: '' });
    expect(window.sessionStorage.getItem(API_KEYS_STORAGE_KEY)).toBeNull();
    window.sessionStorage.setItem(API_KEYS_STORAGE_KEY, '{"ApiKeyAuth": 5, "Other": "x"}');
    expect(readApiKeys()).toEqual({ Other: 'x' });
  });

  it('masks only the key header, whatever its case', () => {
    const headers = [
      { name: 'accept', value: 'application/json' },
      { name: 'X-Api-Key', value: 'sfr_mine' },
    ];
    expect(maskKeyHeader(headers, { name: 'x-api-key', value: 'sfr_mine' })).toEqual([
      { name: 'accept', value: 'application/json' },
      { name: 'X-Api-Key', value: MASKED_KEY },
    ]);
    expect(maskKeyHeader(headers, null)).toBe(headers);
  });
});
