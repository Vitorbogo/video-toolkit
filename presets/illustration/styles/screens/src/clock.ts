// The clock the components read: the instant being drawn, in frames at FPS (fractional when HyperFrames renders at
// another rate).
import { createContext, useContext } from 'react';

export const FrameCtx = createContext(0);
export const useFrame = () => useContext(FrameCtx);
