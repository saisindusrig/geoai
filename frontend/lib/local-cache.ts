/**
 * Bounded, content-addressed IndexedDB cache for verified local assets
 * (e.g., SHA-256 verified CAD mesh typed arrays).
 *
 * Security invariant: callers MUST reauthorize with the backend before serving
 * cached entries; this store is strictly a local bandwidth & CPU optimization.
 */

import { detectLocalHardwareSync } from "./local-hardware";

const DB_NAME = "struvocivil-local-cache-v1";
const STORE_NAME = "entries";
const DB_VERSION = 1;

export type LocalCacheEntry = {
  key: string;
  byteLength: number;
  lastAccessed: number;
  payload: unknown;
};

export type LocalCacheStats = {
  supported: boolean;
  entryCount: number;
  usedBytes: number;
  budgetBytes: number;
};

function hasIndexedDb(): boolean {
  return typeof indexedDB !== "undefined" && indexedDB !== null;
}

function openCacheDb(): Promise<IDBDatabase | null> {
  if (!hasIndexedDb()) return Promise.resolve(null);
  return new Promise((resolve) => {
    try {
      const request = indexedDB.open(DB_NAME, DB_VERSION);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          const store = db.createObjectStore(STORE_NAME, { keyPath: "key" });
          store.createIndex("lastAccessed", "lastAccessed", { unique: false });
        }
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

async function resolveBudgetBytes(overrideBudgetBytes?: number): Promise<number> {
  const hwBudget = overrideBudgetBytes ?? detectLocalHardwareSync().indexedDbCacheBudgetBytes;
  if (typeof navigator !== "undefined" && navigator.storage?.estimate) {
    try {
      const est = await navigator.storage.estimate();
      if (typeof est.quota === "number" && Number.isFinite(est.quota) && est.quota > 0) {
        const safeShare = Math.floor(est.quota * 0.15);
        return Math.max(8 * 1024 * 1024, Math.min(hwBudget, safeShare));
      }
    } catch {
      // Fall back to hardware profile budget
    }
  }
  return hwBudget;
}

export async function getLocalCacheEntry<T>(key: string): Promise<T | null> {
  const db = await openCacheDb();
  if (!db) return null;
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, "readwrite");
      const store = tx.objectStore(STORE_NAME);
      const req = store.get(key);
      req.onsuccess = () => {
        const record = req.result as LocalCacheEntry | undefined;
        if (!record) {
          resolve(null);
          return;
        }
        record.lastAccessed = Date.now();
        store.put(record);
        resolve(record.payload as T);
      };
      req.onerror = () => resolve(null);
      tx.oncomplete = () => db.close();
      tx.onabort = () => db.close();
    } catch {
      db.close();
      resolve(null);
    }
  });
}

export async function putLocalCacheEntry(
  key: string,
  payload: unknown,
  byteLength: number,
  overrideBudgetBytes?: number,
): Promise<boolean> {
  if (!Number.isFinite(byteLength) || byteLength <= 0) return false;
  const budget = await resolveBudgetBytes(overrideBudgetBytes);
  if (byteLength > budget) return false;

  const db = await openCacheDb();
  if (!db) return false;

  return new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, "readwrite");
      const store = tx.objectStore(STORE_NAME);
      const getAllReq = store.getAll();
      getAllReq.onsuccess = () => {
        const existing = (getAllReq.result as LocalCacheEntry[]).filter((e) => e.key !== key);
        existing.sort((a, b) => a.lastAccessed - b.lastAccessed);
        let total = existing.reduce((sum, e) => sum + e.byteLength, 0);
        for (const item of existing) {
          if (total + byteLength <= budget) break;
          store.delete(item.key);
          total -= item.byteLength;
        }
        store.put({
          key,
          byteLength,
          lastAccessed: Date.now(),
          payload,
        } satisfies LocalCacheEntry);
      };
      tx.oncomplete = () => {
        db.close();
        resolve(true);
      };
      tx.onerror = () => {
        db.close();
        resolve(false);
      };
      tx.onabort = () => {
        db.close();
        resolve(false);
      };
    } catch {
      db.close();
      resolve(false);
    }
  });
}

export async function getLocalCacheStats(overrideBudgetBytes?: number): Promise<LocalCacheStats> {
  const budgetBytes = await resolveBudgetBytes(overrideBudgetBytes);
  if (!hasIndexedDb()) {
    return { supported: false, entryCount: 0, usedBytes: 0, budgetBytes };
  }
  const db = await openCacheDb();
  if (!db) {
    return { supported: false, entryCount: 0, usedBytes: 0, budgetBytes };
  }
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, "readonly");
      const store = tx.objectStore(STORE_NAME);
      const req = store.getAll();
      req.onsuccess = () => {
        const entries = req.result as LocalCacheEntry[];
        const usedBytes = entries.reduce((sum, e) => sum + (e.byteLength || 0), 0);
        resolve({
          supported: true,
          entryCount: entries.length,
          usedBytes,
          budgetBytes,
        });
      };
      req.onerror = () => resolve({ supported: true, entryCount: 0, usedBytes: 0, budgetBytes });
      tx.oncomplete = () => db.close();
      tx.onabort = () => db.close();
    } catch {
      db.close();
      resolve({ supported: false, entryCount: 0, usedBytes: 0, budgetBytes });
    }
  });
}

export async function clearLocalCache(): Promise<boolean> {
  const db = await openCacheDb();
  if (!db) return false;
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(STORE_NAME, "readwrite");
      tx.objectStore(STORE_NAME).clear();
      tx.oncomplete = () => {
        db.close();
        resolve(true);
      };
      tx.onerror = () => {
        db.close();
        resolve(false);
      };
      tx.onabort = () => {
        db.close();
        resolve(false);
      };
    } catch {
      db.close();
      resolve(false);
    }
  });
}

export function formatCacheBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${Math.round(bytes)} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
