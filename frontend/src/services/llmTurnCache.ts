// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { EntityType } from "../types/types";
import type { Turn } from "../hooks/useStreamingResponse";
import { migrateLegacyTopicExpertTurn } from "./topicExpertsLegacy";

const DB_NAME = "research-ai";
const DB_VERSION = 1;
const STORE_NAME = "llm_turn_cache";
const ENTITY_INDEX = "by_entity_and_created_at";
const CACHE_VERSION = 1;
export const DEFAULT_TURN_TTL_MS = 60 * 60 * 1000;
const CACHE_WARNING_THROTTLE_MS = 60_000;

const CACHE_BROADCAST = "research-ai-llm-turn-cache";
const tabBroadcastId =
  typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random()}`;

type LlmTurnCacheRecord = {
  id: string;
  entityKey: string;
  turnId: string;
  turn: Turn;
  createdAt: number;
  updatedAt: number;
  expiresAt: number;
  version: number;
};

const cacheWarningLastLoggedAt = new Map<string, number>();

/**
 * Emit a console warning for cache errors, throttled to once per minute per
 * unique `message × error-name` combination to prevent log spam in long sessions.
 */
function logCacheWarning(message: string, error?: unknown): void {
  const key = `${message}:${error instanceof Error ? error.name : "unknown"}`;
  const now = Date.now();
  const lastLoggedAt = cacheWarningLastLoggedAt.get(key) ?? 0;
  if (now - lastLoggedAt < CACHE_WARNING_THROTTLE_MS) return;
  cacheWarningLastLoggedAt.set(key, now);
  console.warn(message, error);
}

function hasIndexedDb(): boolean {
  return typeof indexedDB !== "undefined";
}

export type TurnCacheEntity = {
  id: string;
  type: EntityType;
};

export type TurnCacheKey = {
  entity: TurnCacheEntity;
  /** BCP 47 tag (e.g. from i18n); partitions cache so EN/NL histories do not mix. */
  language: string;
};

/**
 * Normalize a BCP-47 language tag to lowercase trimmed form, defaulting to `"en"`.
 * Used to ensure EN/NL cache partitions are keyed consistently regardless of
 * how the i18n library formats the tag.
 */
function normalizeLanguageTag(tag: string): string {
  const t = tag.trim().toLowerCase();
  return t.length > 0 ? t : "en";
}

/** Stable string for IndexedDB index range and cross-tab sync matching. */
export function cachePartitionKey(key: TurnCacheKey): string {
  return `${key.entity.type}:${key.entity.id}:${normalizeLanguageTag(key.language)}`;
}

/** Build the IndexedDB primary key for a turn record: `"entityKey:turnId"`. */
function buildRecordId(entityKey: string, turnId: string): string {
  return `${entityKey}:${turnId}`;
}

let sharedDb: IDBDatabase | null = null;
let sharedDbOpening: Promise<IDBDatabase | null> | null = null;

function openDbFresh(): Promise<IDBDatabase | null> {
  if (!hasIndexedDb()) return Promise.resolve(null);

  return new Promise((resolve) => {
    try {
      const request = indexedDB.open(DB_NAME, DB_VERSION);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          const store = db.createObjectStore(STORE_NAME, { keyPath: "id" });
          store.createIndex(ENTITY_INDEX, ["entityKey", "createdAt"], { unique: false });
        }
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => {
        logCacheWarning("Failed to open turn cache database.", request.error);
        resolve(null);
      };
      request.onblocked = () => {
        logCacheWarning("Turn cache database open request was blocked.");
        resolve(null);
      };
    } catch (error) {
      logCacheWarning("Unexpected error while opening turn cache database.", error);
      resolve(null);
    }
  });
}

async function getSharedDb(): Promise<IDBDatabase | null> {
  if (sharedDb) return sharedDb;
  if (!sharedDbOpening) {
    sharedDbOpening = openDbFresh().then((db) => {
      sharedDbOpening = null;
      if (db) {
        sharedDb = db;
        db.addEventListener("close", () => {
          sharedDb = null;
        });
      }
      return db;
    });
  }
  return sharedDbOpening;
}

if (typeof window !== "undefined") {
  window.addEventListener("pagehide", () => {
    sharedDb?.close();
    sharedDb = null;
  });
}

/** Lower bound of the IndexedDB key range for `[entityKey, createdAt]` index scans. */
function toRangeKeyPrefix(entityKey: string): [string, number] {
  return [entityKey, 0];
}

/** Upper bound of the IndexedDB key range for `[entityKey, createdAt]` index scans. */
function toRangeKeySuffix(entityKey: string): [string, number] {
  return [entityKey, Number.MAX_SAFE_INTEGER];
}

type MutationKind = "partition" | "global";

function postCacheMutation(entityKey: string, kind: MutationKind): void {
  try {
    const channel = new BroadcastChannel(CACHE_BROADCAST);
    channel.postMessage({ sourceId: tabBroadcastId, entityKey, kind });
    channel.close();
  } catch {
    // BroadcastChannel may be unavailable (e.g. some privacy modes).
  }
}

/**
 * Open an IndexedDB transaction, run `handler` against the turn-cache store,
 * wait for the transaction to commit, and return the handler's result.
 *
 * Returns `null` (and logs a throttled warning) on any IDB error so callers
 * can treat a missing or broken database as a silent no-op rather than a crash.
 *
 * @param mode - IDB transaction mode (`"readonly"` or `"readwrite"`).
 * @param operationName - Human-readable label used in the warning message on failure.
 * @param handler - Async function that performs IDB operations on the store.
 */
async function withStore<T>(
  mode: IDBTransactionMode,
  operationName: string,
  handler: (store: IDBObjectStore) => Promise<T>,
): Promise<T | null> {
  const db = await getSharedDb();
  if (!db) return null;

  try {
    const tx = db.transaction(STORE_NAME, mode);
    const store = tx.objectStore(STORE_NAME);
    const result = await handler(store);
    await new Promise<void>((resolve, reject) => {
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
    return result;
  } catch (error) {
    logCacheWarning(`Turn cache operation failed: ${operationName}.`, error);
    return null;
  }
}

function requestToPromise<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

/** Compute the absolute expiry timestamp for a new cache record. */
function computeExpiresAt(now: number, ttlMs: number): number {
  return now + ttlMs;
}

/**
 * Load all non-expired turns for an entity+language partition from IndexedDB.
 *
 * Expired records (version mismatch or past `expiresAt`) are deleted lazily
 * during the same read transaction. `isStreaming` is reset to `false` so stale
 * cache entries never lock the UI in a perpetual "generating" state.
 * Legacy `topicExperts` payload turns are migrated to Markdown on the way out.
 *
 * @param key - Entity + language pair identifying the cache partition.
 * @returns Turns sorted oldest-first, or an empty array when the cache is unavailable.
 */
export async function getTurnsForEntity(key: TurnCacheKey): Promise<Turn[]> {
  const entityKey = cachePartitionKey(key);
  const now = Date.now();

  const turns = await withStore("readwrite", "getTurnsForEntity", async (store) => {
    const index = store.index(ENTITY_INDEX);
    const range = IDBKeyRange.bound(
      toRangeKeyPrefix(entityKey),
      toRangeKeySuffix(entityKey),
    );
    const records = (await requestToPromise(index.getAll(range))) as LlmTurnCacheRecord[];
    const valid: LlmTurnCacheRecord[] = [];

    for (const record of records) {
      if (record.version !== CACHE_VERSION || record.expiresAt <= now) {
        store.delete(record.id);
        continue;
      }
      valid.push(record);
    }

    valid.sort((a, b) => a.createdAt - b.createdAt);
    return valid.map((record) => {
      const base: Turn = {
        ...record.turn,
        // Streaming state is not resumable across reloads; prevent stale
        // cache entries from locking the UI in a perpetual "generating" state.
        isStreaming: false,
      };
      return migrateLegacyTopicExpertTurn(base, normalizeLanguageTag(key.language));
    });
  });

  return turns ?? [];
}

/**
 * Write or update a batch of turns in IndexedDB for the given partition.
 *
 * Each turn is stored with a fresh `expiresAt` computed from `ttlMs`. The
 * original `createdAt` is preserved when a record already exists so the
 * oldest-first sort order in `getTurnsForEntity` is stable across updates.
 * After a successful write, a `BroadcastChannel` message notifies other tabs.
 *
 * @param key - Entity + language partition key.
 * @param turns - Turns to write; no-op when empty.
 * @param ttlMs - TTL in milliseconds (default: `DEFAULT_TURN_TTL_MS`).
 */
export async function upsertTurns(
  key: TurnCacheKey,
  turns: Turn[],
  ttlMs = DEFAULT_TURN_TTL_MS,
): Promise<void> {
  if (turns.length === 0) return;
  const entityKey = cachePartitionKey(key);

  const ok = await withStore("readwrite", "upsertTurns", async (store) => {
    const languageTag = normalizeLanguageTag(key.language);
    for (const turn of turns) {
      const clean = migrateLegacyTopicExpertTurn(turn, languageTag);
      const id = buildRecordId(entityKey, clean.id);
      const now = Date.now();
      const existing = (await requestToPromise(store.get(id))) as LlmTurnCacheRecord | undefined;
      const record: LlmTurnCacheRecord = {
        id,
        entityKey,
        turnId: clean.id,
        turn: clean,
        createdAt: existing?.createdAt ?? now,
        updatedAt: now,
        expiresAt: computeExpiresAt(now, ttlMs),
        version: CACHE_VERSION,
      };
      store.put(record);
    }
    return true;
  });
  if (ok) postCacheMutation(entityKey, "partition");
}

export async function deleteTurn(key: TurnCacheKey, turnId: string): Promise<void> {
  const entityKey = cachePartitionKey(key);
  const id = buildRecordId(entityKey, turnId);
  const ok = await withStore("readwrite", "deleteTurn", async (store) => {
    store.delete(id);
    return true;
  });
  if (ok) postCacheMutation(entityKey, "partition");
}

export async function pruneExpired(now = Date.now()): Promise<void> {
  const ok = await withStore("readwrite", "pruneExpired", async (store) => {
    const records = (await requestToPromise(store.getAll())) as LlmTurnCacheRecord[];
    for (const record of records) {
      if (record.version !== CACHE_VERSION || record.expiresAt <= now) {
        store.delete(record.id);
      }
    }
    return true;
  });
  if (ok) postCacheMutation("__all__", "global");
}

/**
 * Subscribe to cross-tab cache mutations via `BroadcastChannel`.
 *
 * `onMutated` fires only for messages from **other** tabs (own writes are
 * filtered by `tabBroadcastId`). The `kind` field distinguishes a single-entity
 * partition write (`"partition"`) from a full-store prune (`"global"`).
 *
 * Returns a no-op unsubscribe function when `BroadcastChannel` is unavailable
 * (e.g. some private-browsing modes).
 *
 * @param onMutated - Callback receiving `{ entityKey, kind }` for each foreign write.
 * @returns Unsubscribe function — call it in a `useEffect` cleanup to avoid memory leaks.
 */
export function subscribeTurnCacheMutations(
  onMutated: (info: { entityKey: string; kind: MutationKind }) => void,
): () => void {
  if (typeof BroadcastChannel === "undefined") {
    return () => {};
  }
  let channel: BroadcastChannel;
  try {
    channel = new BroadcastChannel(CACHE_BROADCAST);
  } catch {
    return () => {};
  }
  channel.onmessage = (event: MessageEvent<{ sourceId?: string; entityKey?: string; kind?: MutationKind }>) => {
    const data = event.data;
    if (!data || data.sourceId === tabBroadcastId) return;
    const entityKey = typeof data.entityKey === "string" ? data.entityKey : "";
    const kind: MutationKind = data.kind === "global" ? "global" : "partition";
    onMutated({ entityKey, kind });
  };
  return () => channel.close();
}
