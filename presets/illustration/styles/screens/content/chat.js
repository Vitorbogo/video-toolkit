// What the chat shows. Every text here is content: approved by the author, in the video's spoken language.
// Times are seconds in the illustration, from `sfx.py marks`: the word that names the message.
window.CONTENT = {
  person: "Assistant",         // who the chat is with
  avatar: "bot",               // "user", "bot" or "users" (default "user")
  status: "online",            // under the name (optional)
  typing: "typing...",         // in the status's place while the other side types (optional)
  day: "Today",                // the line above the first message (optional)
  placeholder: "Message",      // the empty composer
  // read: "Read",             // under the last message, when it is from "me" (optional)
  // enter: 0.5,               // when the window comes in (default: there from the start)
  // leave: 11.5,              // when it goes (default: stays to the end)
  messages: [
    // at: when it is sent ("me") or arrives ("them"); typing it is shown before that by itself.
    // At or before `enter`: already in the thread when the window shows.
    { at: 0, from: "them", text: "Hi! What are we working on?" },
    { at: 2, from: "me", text: "The login page logs people out" },
    { at: 5.2, from: "them", text: "Found it: the session ends too early" },
    { at: 7.6, from: "me", text: "Can you fix it?" },
    { at: 9.2, from: "them", text: "Fixed: the tests pass and people stay logged in" },
  ],
};
