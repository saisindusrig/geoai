/** Observe only this synthetic scene's canvas; never query another renderer. */
export function observeSceneContext(canvas: HTMLCanvasElement, onLost: () => void, isContextLost: () => boolean) {
  let active = true;
  let reported = false;
  const reportLoss = () => {
    if (!active || reported) return;
    reported = true;
    onLost();
  };
  const handleLoss = (event: Event) => {
    if (!active) return;
    event.preventDefault();
    reportLoss();
  };
  canvas.addEventListener("webglcontextlost", handleLoss);
  const dispose = () => {
    active = false;
    canvas.removeEventListener("webglcontextlost", handleLoss);
  };
  // Subscribe before sampling so loss before effect attachment (or during the
  // sample) cannot leave a blank canvas without the existing fallback.
  try {
    if (isContextLost()) reportLoss();
  } catch (error) {
    dispose();
    throw error;
  }
  return dispose;
}
