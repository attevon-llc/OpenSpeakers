/**
 * Colours a `.range` slider up to its value. WebKit has no pseudo-element for the filled part, so the
 * track's gradient reads `--fill`. Use as `{@attach rangeFill(value)}`; it runs again when value does.
 */
export const rangeFill = (value: number) => (node: HTMLInputElement) => {
  const min = Number(node.min || 0);
  const max = Number(node.max || 100);
  const share = max > min ? (value - min) / (max - min) : 0;
  node.style.setProperty('--fill', `${Math.min(1, Math.max(0, share)) * 100}%`);
};
