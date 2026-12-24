// The `code` variant: code-plan.ts decides, CodeWindow draws.
import { CodeWindow } from './cinetic/CodeWindow';
import { planCode } from './code-plan';
import type { Screen } from './stage';

export const code: Screen = (content, stage) => {
  const plan = planCode(content, stage);
  return { view: <CodeWindow L={stage.L} plan={plan} />, instants: plan.instants };
};
