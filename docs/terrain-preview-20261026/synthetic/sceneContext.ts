/** Observe only this synthetic scene's canvas; never query another renderer. */
export function observeSceneContext(canvas: HTMLCanvasElement, onLost: () => void) {
  const handleLoss = (event: Event) => {
    event.preventDefault();
    onLost();
  };
  canvas.addEventListener("webglcontextlost", handleLoss);
  return () => canvas.removeEventListener("webglcontextlost", handleLoss);
}
