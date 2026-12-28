import { useSession } from "./session";
import type { Transport } from "./transport";

/** Real requests to the address and with the token of this session. */
export const live: Transport = {
  mode: "live",
  send(path, init = {}) {
    const { base, token } = useSession.getState();
    const headers = new Headers(init.headers);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    return fetch(base + path, { ...init, headers });
  },
};
