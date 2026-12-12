const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('struvoCredentials', Object.freeze({
  hasManagedCredential: () => ipcRenderer.invoke('credentials:has'),
  setManagedCredential: value => ipcRenderer.invoke('credentials:set', value),
  clearManagedCredential: () => ipcRenderer.invoke('credentials:clear'),
}));
