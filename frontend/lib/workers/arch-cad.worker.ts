/// <reference lib="webworker" />

import {
  processWorkerRequest,
  type ArchCadWorkerRequest,
} from "@/lib/arch-cad-worker-core";

self.onmessage = (event: MessageEvent<ArchCadWorkerRequest>) => {
  const { response, transferables } = processWorkerRequest(event.data);
  self.postMessage(response, transferables);
};
