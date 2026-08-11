declare module "react" {
  export type Dispatch<A> = (value: A) => void;
  export type ReactNode = import("react/jsx-runtime").JSX.Element | string | number | boolean | null | undefined;
  export type SetStateAction<S> = S | ((previous: S) => S);
  export const StrictMode: (props: { children?: ReactNode }) => import("react/jsx-runtime").JSX.Element;
  export function useEffect(effect: () => void | (() => void), dependencies?: unknown[]): void;
  export function useMemo<T>(factory: () => T, dependencies: unknown[]): T;
  export function useRef<T>(initialValue: T): { current: T };
  export function useRef<T>(initialValue: T | null): { current: T | null };
  export function useState<S>(initialState: S | (() => S)): [S, Dispatch<SetStateAction<S>>];
}

declare module "react-dom/client" {
  export function createRoot(container: Element | DocumentFragment): {
    render(children: import("react/jsx-runtime").JSX.Element): void;
  };
}

declare namespace React {
  interface ChangeEvent<T = Element> {
    target: T;
  }
}

declare namespace JSX {
  interface IntrinsicAttributes {
    key?: string | number;
  }
  interface IntrinsicElements {
    [elementName: string]: Record<string, unknown>;
  }
}

declare module "react/jsx-runtime" {
  export namespace JSX {
    interface Element {}
    interface IntrinsicAttributes {
      key?: string | number;
    }
    interface IntrinsicElements {
      [elementName: string]: Record<string, unknown>;
    }
  }
}

declare module "react/jsx-dev-runtime" {
  export * from "react/jsx-runtime";
}
