import "@testing-library/jest-dom/vitest";

const store: Record<string, string> = {};
const customLocalStorage = {
  getItem: (key: string) => store[key] || null,
  setItem: (key: string, value: string) => {
    store[key] = value.toString();
  },
  removeItem: (key: string) => {
    delete store[key];
  },
  clear: () => {
    for (const key of Object.keys(store)) {
      delete store[key];
    }
  },
};
Object.defineProperty(globalThis, "localStorage", {
  value: customLocalStorage,
  writable: true,
});
if (typeof window !== "undefined") {
  Object.defineProperty(window, "localStorage", {
    value: customLocalStorage,
    writable: true,
  });
}
