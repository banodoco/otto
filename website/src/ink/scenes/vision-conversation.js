// The first three seconds belong to the drawing. The room then carries on
// talking. Partners share a cue, but look, speak and listen at different times.
import {ease} from '../paths.js'

export const roomTime = t => t < 3.2 ? t : 3.2 + (t - 3.2) % 32
export const beat = (t, start, rise, end, fall) => ease(t, start, rise) - ease(t, end, fall)
export const present = s => s.still ? 0 : 1 - (s.leave || 0)
export const poke = (s, id) => s.poke === id && !s.still ? s.sincePoke : Infinity

// Also used when Red springs up to catch the rolled map.
export function readiness(t) {
  const u = roomTime(t)
  return .8 * beat(u, 3.67, .57, 14.06, .33)
    + .77 * beat(u, 15.58, .6, 26.65, .38)
    + .94 * beat(u, 29.43, .46, 33.65, .53)
}

export function discussion(t) {
  const at = roomTime(t)
  return {
    at,
    // Who is going to ask? The apprentice half-raises a hand, thinks better
    // of it, then tries again. The presenter sees the second attempt.
    question: .46 * beat(at, 8.19, .29, 8.55, .28) + beat(at, 8.93, .38, 10.36, .44),
    listen: beat(at, 9.23, .21, 10.12, .23),
    explain: beat(at, 10.22, .45, 11.84, .5),
    // A proposed span, measured in hands. Red has a much bigger idea.
    span: beat(at, 12.78, .43, 13.95, .44),
    answer: beat(at, 13.65, .35, 14.64, .41),
    back: beat(at, 15.08, .16, 16.03, .31),
    // The person with the bag wants to get across, too.
    wave: beat(at, 21.51, .38, 22.75, .41),
    river: beat(at, 22.92, .4, 24.16, .64),
    boast: beat(at, 26.91, .39, 28.83, .55),
    doubt: beat(at, 28.05, .23, 29.64, .48),
  }
}
