const storeIdentity = process.env.STRUVO_STORE_IDENTITY;
const storePublisher = process.env.STRUVO_STORE_PUBLISHER;
if (Boolean(storeIdentity) !== Boolean(storePublisher)) {
  throw new Error('Set both STRUVO_STORE_IDENTITY and STRUVO_STORE_PUBLISHER from Partner Center.');
}

module.exports = {
  appId: 'com.struvocivil.desktop',
  productName: 'StruvoCivil',
  directories: { output: 'dist', buildResources: '.release' },
  artifactName: 'StruvoCivil-${version}-${arch}.${ext}',
  asar: true,
  fileOptions: {
    files: [
      'shell/**',
      '.release/icon.png',
      '.release/workspace/**',
      '.release/workspace/node_modules/**',
      '!.release/workspace/**/.env*',
      '!.release/workspace/**/*.map',
    ],
    extraResources: [{ from: '.release/backend', to: 'backend' }],
  },
  beforePack: './scripts/check-release.cjs',
  afterPack: './scripts/check-archive.cjs',
  electronFuses: {
    runAsNode: false,
    enableNodeOptionsEnvironmentVariable: false,
    enableNodeCliInspectArguments: false,
    enableCookieEncryption: true,
    onlyLoadAppFromAsar: true,
    enableEmbeddedAsarIntegrityValidation: true,
  },
  win: {
    icon: '.release/icon.png',
    target: [{ target: 'nsis', arch: ['x64'] }, { target: 'msix', arch: ['x64'] }],
  },
  nsis: {
    artifactName: 'StruvoCivil-Setup-${version}-${arch}.${ext}',
    oneClick: false,
    perMachine: false,
    allowToChangeInstallationDirectory: true,
  },
  msix: {
    identityName: storeIdentity || 'StruvoCivil.Desktop',
    applicationId: 'StruvoCivil.Desktop',
    publisher: storePublisher || 'CN=StruvoCivil',
    publisherDisplayName: 'StruvoCivil',
    capabilities: ['runFullTrust', 'internetClient'],
    showNameOnTiles: true,
    minVersion: '10.0.19041.0',
    enforcePackageIntegrity: true,
  },
};
