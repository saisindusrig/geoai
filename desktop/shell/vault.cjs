const { safeStorage } = require('electron');
const fs = require('node:fs/promises');
const path = require('node:path');
const { randomUUID } = require('node:crypto');

function credentialVault(directory) {
  const target = path.join(directory, 'managed-ai.dpapi');
  let writes = Promise.resolve();
  function serialize(action) {
    const operation = writes.then(action);
    writes = operation.catch(() => {});
    return operation;
  }
  return {
    async read() {
      await writes;
      if (!safeStorage.isEncryptionAvailable()) return null;
      try {
        return safeStorage.decryptString(await fs.readFile(target));
      } catch (error) {
        if (error.code === 'ENOENT') return null;
        throw error;
      }
    },
    set(value) {
      return serialize(async () => {
        if (typeof value !== 'string' || value.length > 8192 || !/^[A-Za-z0-9._~+\/-]+=*$/.test(value) ||
            !safeStorage.isEncryptionAvailable()) return false;
        const temporary = `${target}.${randomUUID()}.tmp`;
        try {
          await fs.writeFile(temporary, safeStorage.encryptString(value), { flag: 'wx' });
          await fs.rename(temporary, target);
          return true;
        } finally {
          await fs.rm(temporary, { force: true });
        }
      });
    },
    clear() {
      return serialize(async () => {
        await fs.rm(target, { force: true });
        return true;
      });
    },
  };
}

module.exports = { credentialVault };
