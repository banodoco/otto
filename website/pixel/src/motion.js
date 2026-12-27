export const clamp = (n) => Math.max(0, Math.min(1, n))
export const smooth = (n) => clamp(n) ** 2 * (3 - 2 * clamp(n))
export const mix = (a, b, t) => a + (b - a) * t
export const ramp = (n, a, b) => smooth((n - a) / (b - a))
