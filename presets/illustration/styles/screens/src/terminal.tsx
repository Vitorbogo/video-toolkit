// The `terminal` variant: terminal-plan.ts decides, Terminal draws.
import { Terminal } from './cinetic/Terminal';
import type { Screen } from './stage';
import { planTerminal } from './terminal-plan';

export const terminal: Screen = (content, stage) => {
  const plan = planTerminal(content, stage);
  return { view: <Terminal L={stage.L} plan={plan} />, instants: plan.instants };
};
