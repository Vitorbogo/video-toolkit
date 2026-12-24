// The `chat` variant: chat-plan.ts decides, ChatThread draws.
import { planChat } from './chat-plan';
import { ChatThread } from './cinetic/ChatThread';
import type { Screen } from './stage';

export const chat: Screen = (content, stage) => {
  const plan = planChat(content, stage);
  return { view: <ChatThread L={stage.L} plan={plan} />, instants: plan.instants };
};
