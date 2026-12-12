"use client";

import { FormEvent, useEffect, useState } from "react";

type CredentialBridge = {
  hasManagedCredential(): Promise<boolean>;
  setManagedCredential(value: string): Promise<boolean>;
  clearManagedCredential(): Promise<boolean>;
};

export default function Credentials() {
  const [saved, setSaved] = useState(false);
  const [message, setMessage] = useState("");
  const bridge = () => (window as Window & { struvoCredentials?: CredentialBridge }).struvoCredentials;

  useEffect(() => {
    void bridge()?.hasManagedCredential().then(setSaved).catch(() => setMessage("Credential storage is unavailable."));
  }, []);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const field = event.currentTarget.elements.namedItem("credential") as HTMLInputElement;
    const credential = field.value.trim();
    field.value = "";
    try {
      if (!await bridge()?.setManagedCredential(credential)) throw new Error();
      setSaved(true);
      setMessage("Managed AI credential saved.");
    } catch {
      setMessage("Enter a valid managed AI access token. Windows credential encryption must be available.");
    }
  }

  async function clear() {
    try {
      if (!await bridge()?.clearManagedCredential()) throw new Error();
      setSaved(false);
      setMessage("Managed AI credential removed.");
    } catch {
      setMessage("The credential could not be removed.");
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-xl flex-col gap-5 p-6">
      <h1 className="text-2xl font-semibold">Managed AI credentials</h1>
      <p className="text-muted-foreground">Use an access token issued for your StruvoCivil account. Windows encrypts the saved token for this account.</p>
      <form className="flex flex-col items-start gap-3" onSubmit={save}>
        <label htmlFor="credential">Access token</label>
        <input id="credential" name="credential" type="password" required autoComplete="off" maxLength={8192}
          className="w-full rounded-md border border-border bg-background px-3 py-2" />
        <button className="rounded-md bg-primary px-4 py-2 text-primary-foreground" type="submit">Save token</button>
      </form>
      {saved && <button className="self-start rounded-md border border-border px-4 py-2" onClick={() => void clear()}>Remove saved token</button>}
      <p role="status">{message || (saved ? "A token is saved." : "")}</p>
    </main>
  );
}
