"use client";
import { useEffect, useRef, useState } from "react";
import { downloadFile } from "@/lib/download";
import { Button, type ButtonProps } from "./button";

export function DownloadButton({ path, filename, children, disabled, ...props }: ButtonProps & { path: string; filename: string }) {
  const lock = useRef(false);
  const scope = useRef<{alive:boolean;controller:AbortController|null}>({alive:true,controller:null});
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(()=>{
    const current={alive:true,controller:null as AbortController|null};scope.current=current;lock.current=false;
    queueMicrotask(()=>{if(current.alive&&!current.controller){setBusy(false);setFailed(false);}});
    return()=>{current.alive=false;current.controller?.abort();};
  },[path,filename]);
  return <Button {...props} disabled={disabled || busy} aria-busy={busy} onClick={async () => {
    if (lock.current) return;
    lock.current = true; setBusy(true); setFailed(false);
    const current=scope.current;current.controller=new AbortController();
    try { await downloadFile(path, filename, current.controller.signal); } catch { if(current.alive)setFailed(true); }
    finally { if(current.alive&&scope.current===current){lock.current = false; setBusy(false);} }
  }}>{busy ? "Preparing download…" : failed ? <>Retry: {children}</> : children}</Button>;
}
