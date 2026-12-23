// Stands in for Math.random in every bundle (jsbundle.py): React names its internal keys with it, and HyperFrames' lint
// refuses a script that calls it. A fixed sequence (mulberry32), the same on every run. Not for a component: frames are
// asked for in any order, so a drawn value has to come from its own index.
let seed = 1;
export const seededRandom = () => {
  seed = (seed + 0x6d2b79f5) | 0;
  let t = Math.imul(seed ^ (seed >>> 15), seed | 1);
  t = (t + Math.imul(t ^ (t >>> 7), t | 61)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
