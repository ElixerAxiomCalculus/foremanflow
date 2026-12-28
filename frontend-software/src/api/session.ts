import { create } from "zustand";

interface Session {
  base: string;
  token: string;
  setToken: (token: string) => void;
  connect: (base: string, token: string) => void;
}

/** Address and token of the service; both live in memory only. */
export const useSession = create<Session>((set) => ({
  base: import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8000",
  token: "",
  setToken: (token) => set({ token }),
  connect: (base, token) => set({ base, token }),
}));
