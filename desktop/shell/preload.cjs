const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('struvoCredentials', Object.freeze({
  hasManagedCredential: () => ipcRenderer.invoke('credentials:has'),
  setManagedCredential: value => ipcRenderer.invoke('credentials:set', value),
  clearManagedCredential: () => ipcRenderer.invoke('credentials:clear'),
}));

contextBridge.exposeInMainWorld('struvoDesktop', Object.freeze({
  cad2d: Object.freeze({
    pickLocalTool: () => ipcRenderer.invoke('cad2d:pick-local-tool'),
    listLocalTools: () => ipcRenderer.invoke('cad2d:list-local-tools'),
    listVerifiedExports: () => ipcRenderer.invoke('cad2d:list-verified-exports'),
    openExportedFile: (exportIdOrOptions, toolId) => {
      const payload = exportIdOrOptions && typeof exportIdOrOptions === 'object'
        ? { exportId: exportIdOrOptions.exportId, toolId: exportIdOrOptions.toolId }
        : { exportId: exportIdOrOptions, toolId };
      return ipcRenderer.invoke('cad2d:open-exported-file', payload);
    },
  }),
}));
